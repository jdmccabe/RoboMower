"""Bounded identity/status reads through the owner's identified USB interface.

Uses the existing linked protocol implementation and vendor serial defaults.
Only temporary link setup/teardown, protocol negotiation and fixed getters are
allowed. No authentication, PIN, update, reset, motor or storage-write commands.
The serial handle is closed on every exit. RTS/DTR are disabled before opening.
"""
import argparse
import asyncio
import json
import struct
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "tools/usb-python-deps"))

import serial
from serial.tools import list_ports
from ble_status import Session, valid_frame

EXPECTED_USB_SERIAL = "485553314853"
EXPECTED_MAIN = "40.16_Main-App-P21NA_112.3"
EXPECTED_MOWER_SERIAL = 123456789
READS = (
    ("node_version", 96, 0),
    ("software_package", 4698, 22),
    ("mower_serial", 4698, 10),
    ("login_level", 4664, 0),
    ("battery_percent", 4106, 20),
)


class UsbSession(Session):
    def __init__(self, handle):
        super().__init__(None)
        self.handle = handle

    def check_request(self, packet):
        if not valid_frame(packet):
            raise ValueError("Invalid outgoing protocol frame")
        channel = int.from_bytes(packet[4:8], "little")
        payload = packet[10:-2]
        own = self.channel.to_bytes(4, "little")
        if channel == 0 and packet[8] == 0:
            if payload == b"\x14" + own + b"\0\0\0\0Main\0":
                return
            if payload == b"\x02" + own:
                return
        if channel == self.channel:
            if packet[8] == 0 and payload == b"\x08\x01":
                return
            if packet[8] == 1 and len(payload) == 8 and payload[:2] == b"\0\xaf":
                major, minor, size = struct.unpack("<HHH", payload[2:])
                if size == 0 and (major, minor) in {(a, b) for _, a, b in READS}:
                    return
        raise ValueError("Request outside fixed USB identification allowlist")

    async def exchange(self, request, predicate):
        self.check_request(request)
        request = self.prepare_request(request)
        self.report["sent_packets"].append(request.hex())
        written = self.handle.write(request)
        if written != len(request):
            raise RuntimeError("Incomplete serial write; no retry")
        deadline = asyncio.get_running_loop().time() + 6
        while asyncio.get_running_loop().time() < deadline:
            if self.handle.in_waiting:
                self.receive(None, self.handle.read(min(self.handle.in_waiting, 4096)))
            while not self.queue.empty():
                response = self.queue.get_nowait()
                if self.response_matches(request, response, predicate):
                    return response
            await asyncio.sleep(0.02)
        raise TimeoutError("No matching USB protocol response; no retry")


async def run(args):
    report = {"utc": datetime.now(timezone.utc).isoformat(), "port": args.port,
              "scope": "USB identity and fixed status getters only",
              "serial_settings": {"baud": 115200, "data_bits": 8,
                                  "parity": "none", "stop_bits": 1,
                                  "rts": False, "dtr": False}}
    session = None
    handle = None
    try:
        matches = [p for p in list_ports.comports() if p.device.upper() == args.port.upper()]
        if len(matches) != 1:
            raise RuntimeError("Identified COM port not uniquely present")
        device = matches[0]
        report["usb_device"] = {"vid": device.vid, "pid": device.pid,
                                "serial": device.serial_number,
                                "description": device.description}
        if (device.vid, device.pid, device.serial_number) != (0x0483, 0x5740, EXPECTED_USB_SERIAL):
            raise RuntimeError("USB identity differs; port will not be opened")
        handle = serial.Serial(port=None, baudrate=115200, bytesize=8,
                               parity=serial.PARITY_NONE, stopbits=1,
                               timeout=0, write_timeout=2,
                               rtscts=False, dsrdtr=False, xonxoff=False)
        handle.dtr = False
        handle.rts = False
        handle.port = device.device
        handle.open()
        report["port_opened"] = True
        session = UsbSession(handle)
        await session.read_status(queries=READS)
        query_map = {q["name"]: q for q in session.report["queries"]}
        identity = query_map["node_version"]
        serial_number = query_map["mower_serial"]
        report["expected_main_version_matches"] = identity.get("result") == 0 and identity.get("text") == EXPECTED_MAIN
        report["owner_serial_matches"] = serial_number.get("result") == 0 and serial_number.get("value") == EXPECTED_MOWER_SERIAL
        report["identification_complete"] = report["expected_main_version_matches"] and report["owner_serial_matches"]
    except Exception as error:
        report["error"] = type(error).__name__ + ": " + str(error)
    finally:
        if session is not None:
            await session.close_link()
            report.update(session.report)
        if handle is not None:
            handle.close()
            report["port_closed"] = not handle.is_open
        with args.output.open("x", encoding="utf-8") as target:
            json.dump(report, target, indent=2)
            target.write("\n")
    print(json.dumps({k: v for k, v in report.items() if k in (
        "port", "identification_complete", "expected_main_version_matches",
        "owner_serial_matches", "queries", "error", "port_closed")}, indent=2))
    return 0 if report.get("identification_complete") else 2


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists() or not args.output.parent.is_dir():
        parser.error("output must be a new file in an existing directory")
    raise SystemExit(asyncio.run(run(args)))
