"""Bounded, fixed read requests over an Automower linked BLE session.

Writes establish a temporary protocol channel and request status only. Optional
normal Bluetooth pairing is explicit. No PIN, update action, file write,
configuration, or motor command is provided.
Framing is based on the locally inspected AutoMower-BLE and TifBase sources.
"""
import argparse
import asyncio
import json
import secrets
from datetime import datetime, timezone
from pathlib import Path

from bleak import BleakClient, BleakScanner

WRITE = "98bd0002-0b0e-421a-84e5-ddbf75dc6de4"
READ = "98bd0003-0b0e-421a-84e5-ddbf75dc6de4"
QUERIES = (
    ("node_version", 96, 0),
    ("software_package", 4698, 22),
    ("fota_available", 5296, 1),
    ("fota_state", 5296, 6),
    ("fota_update_version", 5296, 9),
    ("login_level", 4664, 0),
    ("fota_connection_status", 5296, 7),
    ("fota_last_check", 5296, 12),
    ("fota_bundle_not_found", 5296, 33),
    ("fota_invalid_hw_config", 5296, 34),
    ("fota_enabled", 5296, 3),
    ("fota_service_requested", 5296, 24),
    ("fota_connection_statistics", 5296, 25),
    ("fota_ready", 5296, 27),
    ("fota_transfer_progress", 5296, 36),
    ("last_install_result", 6586, 0),
    ("last_install_time", 6586, 2),
    ("install_should_apply_config", 6586, 3),
)


def crc(data):
    value = 0
    for byte in data:
        value ^= byte
        for _ in range(8):
            value = (value >> 1) ^ (0x8C if value & 1 else 0)
    return value


def frame(channel, payload, linked=1):
    data = bytearray(b"\x02\xfd")
    data += (len(payload) + 8).to_bytes(2, "little")
    data += channel.to_bytes(4, "little") + bytes([linked, 0])
    data[9] = crc(data[1:9])
    data += payload
    data += bytes([crc(data[1:]), 3])
    return bytes(data)


def valid_frame(data):
    return (len(data) >= 12 and data[:2] == b"\x02\xfd"
            and len(data) == int.from_bytes(data[2:4], "little") + 4
            and data[-1] == 3 and data[9] == crc(data[1:9])
            and data[-2] == crc(data[1:-2]))


class Session:
    def __init__(self, client):
        self.client = client
        self.buffer = bytearray()
        self.queue = asyncio.Queue()
        # Vendor LinkHost uses Random.Next(1, int.MaxValue). This mower silently
        # drops Connect requests with the high bit set despite the uint32 wire field.
        self.channel = secrets.randbelow(0x7FFFFFFE) + 1
        self.transaction_id = 0
        self.report = {"channel": self.channel, "queries": [], "received_chunks": [], "sent_packets": []}

    def receive(self, _sender, data):
        if len(self.report["received_chunks"]) < 100:
            self.report["received_chunks"].append(bytes(data).hex())
        self.buffer.extend(data)
        while len(self.buffer) >= 4:
            start = self.buffer.find(b"\x02\xfd")
            if start < 0:
                self.buffer[:] = self.buffer[-1:]
                return
            if start:
                del self.buffer[:start]
            if len(self.buffer) < 4:
                return
            length = int.from_bytes(self.buffer[2:4], "little") + 4
            if not 12 <= length <= 65539:
                del self.buffer[0]
                continue
            if len(self.buffer) < length:
                return
            packet = bytes(self.buffer[:length])
            del self.buffer[:length]
            if valid_frame(packet):
                self.queue.put_nowait(packet)

    def prepare_request(self, request):
        if not valid_frame(request):
            raise ValueError("Invalid outgoing protocol frame")
        if request[8] == 1 and len(request) >= 20 and request[10] == 0:
            # Vendor LinkManagerEncoder allocates a nonzero byte transaction ID
            # for every protocol-2 request. Reusing 0xAF can accept an earlier
            # duplicate reply as the next file chunk or listing entry.
            self.transaction_id = self.transaction_id % 255 + 1
            payload = b"\0" + bytes([self.transaction_id]) + request[12:-2]
            return frame(int.from_bytes(request[4:8], "little"), payload, request[8])
        return request

    def response_matches(self, request, response, predicate):
        if request[8] == 1 and len(request) >= 20 and request[10] == 0:
            if (len(response) < 21 or response[8] != 1 or response[10] != 1
                    or response[4:8] != request[4:8] or response[11] != request[11]):
                return False
            # Existing fixed-operation predicates use 0xAF as a schema marker.
            # Normalize only their view; callers and evidence retain wire bytes.
            view = frame(int.from_bytes(response[4:8], "little"),
                         b"\x01\xaf" + response[12:-2], response[8])
            return predicate(view)
        return predicate(response)

    async def exchange(self, request, predicate):
        request = self.prepare_request(request)
        self.report["sent_packets"].append(request.hex())
        for offset in range(0, len(request), 17):
            await self.client.write_gatt_char(WRITE, request[offset:offset+17], response=False)
        async with asyncio.timeout(10):
            while True:
                response = await self.queue.get()
                if self.response_matches(request, response, predicate):
                    return response

    async def read_status(self, node_name="Main", node_type=0, queries=QUERIES):
        report = self.report
        # LinkManager.Connect: new channel, generic node type, node name Main.
        setup = frame(0, b"\x14" + self.channel.to_bytes(4, "little")
                      + node_type.to_bytes(4, "little") + node_name.encode("ascii") + b"\0", linked=0)
        response = await self.exchange(setup, lambda p: p[10] == 0x15)
        report["connect_response"] = response.hex()
        # The vendor schema includes responseId itself in outParams; the
        # uint32 newLinkId follows byte 0x15 directly, with no result byte.
        if len(response) != 17 or response[8] != 0:
            raise RuntimeError("Unexpected LinkManager.Connect response format")
        assigned = int.from_bytes(response[11:15], "little")
        if assigned != self.channel:
            raise RuntimeError("Unexpected channel ID in connect response")
        handshake = await self.exchange(frame(self.channel, b"\x08\x01", linked=0),
                                        lambda p: p[10] == 0x09 and p[4:8] == self.channel.to_bytes(4, "little"))
        report["handshake_response"] = handshake.hex()
        # Vendor DecodePayloadType returns the result byte as the selected
        # payload type (1), rather than treating it as a zero-success code.
        if len(handshake) != 15 or handshake[11:13] != b"\x01\x01":
            raise RuntimeError("Mower did not accept protocol 1")
        for name, major, minor in queries:
            payload = b"\x00\xaf" + major.to_bytes(2, "little") + minor.to_bytes(2, "little") + b"\0\0"
            response = await self.exchange(frame(self.channel, payload), lambda p:
                len(p) >= 21 and p[4:8] == self.channel.to_bytes(4, "little")
                and p[10:16] == b"\x01\xaf" + major.to_bytes(2, "little") + minor.to_bytes(2, "little"))
            length = int.from_bytes(response[17:19], "little")
            if len(response) != length + 21:
                raise RuntimeError("Response payload length mismatch")
            data = response[19:-2]
            item = {"name": name, "result": response[16], "payload_hex": data.hex()}
            if name in ("node_version", "software_package", "fota_update_version"):
                item["text"] = data.rstrip(b"\0").decode("ascii", errors="replace")
            elif len(data) <= 4:
                item["value"] = int.from_bytes(data, "little")
            report["queries"].append(item)
        return report

    async def close_link(self):
        if "connect_response" not in self.report:
            return
        try:
            response = await self.exchange(frame(0, b"\x02" + self.channel.to_bytes(4, "little"), linked=0),
                                           lambda p: p[10] == 3)
            self.report["close_link_response"] = response.hex()
        except Exception as error:
            self.report["close_link_error"] = type(error).__name__ + ": " + str(error)


async def run(args):
    report = {"utc": datetime.now(timezone.utc).isoformat(), "address": args.address}
    try:
        device = await BleakScanner.find_device_by_address(args.address, timeout=10)
        if device is None:
            raise RuntimeError("Mower not found")
        async with BleakClient(device, timeout=30 if args.pair else 15, pair=args.pair) as client:
            session = Session(client)
            await client.start_notify(READ, session.receive)
            try:
                await asyncio.sleep(5)
                report.update(await session.read_status())
            finally:
                await session.close_link()
                report.update(session.report)
                await client.stop_notify(READ)
    except Exception as error:
        report["error"] = type(error).__name__ + ": " + str(error)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as target:
        json.dump(report, target, indent=2)
        target.write("\n")
    print("Status report saved. " + (report.get("error") or "Read requests completed."))
    return 2 if "error" in report else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--address", required=True)
    parser.add_argument("--pair", action="store_true", help="Request normal OS Bluetooth pairing")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("output already exists")
    raise SystemExit(asyncio.run(run(args)))
