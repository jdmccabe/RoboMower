"""One owner-PIN login and one FOTA download check; never installs firmware.

PIN input uses a masked terminal prompt or stdin from the local masked GUI.
No PIN argument, environment variable, saved PIN, retry, or firmware-apply API.
"""
import argparse
import asyncio
import getpass
import json
import re
import struct
import sys
from pathlib import Path
from datetime import datetime, timezone
from bleak import BleakClient, BleakScanner
from ble_status import Session, READ, WRITE, frame


class OperatorSession(Session):
    def ensure_capture_ready(self):
        capture_state = getattr(self, 'capture_state', None)
        if capture_state is None:
            return
        state = json.loads(capture_state.read_text(encoding='utf-8-sig'))
        started = datetime.fromisoformat(state['startedUtc'].replace('Z', '+00:00'))
        age = (datetime.now(timezone.utc) - started).total_seconds()
        if state.get('phase') != 'recording' or not state.get('trafficVerified') or not 30 <= age <= 180:
            raise RuntimeError('Capture is not in the verified recording window; no update check sent')

    async def request(self, major, minor, data=b"", secret=False):
        allowed = {(4664, 0), (4664, 4), (4664, 15), (4664, 22),
                   (5296, 6), (5296, 7), (5296, 8), (5296, 9), (5296, 31), (5296, 38)}
        if (major, minor) not in allowed:
            raise ValueError("Not an operator-check operation")
        packet = frame(self.channel, b"\0\xaf" + struct.pack("<HHH", major, minor, len(data)) + data)
        predicate = lambda p: (len(p) >= 21 and p[4:8] == self.channel.to_bytes(4, "little")
                              and p[10:16] == b"\x01\xaf" + struct.pack("<HH", major, minor))
        if secret:
            # Do not pass PIN bytes through Session.exchange's packet logging.
            self.report["sent_packets"].append("<owner PIN request omitted>")
            for offset in range(0, len(packet), 17):
                await self.client.write_gatt_char(WRITE, packet[offset:offset+17], response=False)
            async with asyncio.timeout(10):
                while True:
                    response = await self.queue.get()
                    if predicate(response):
                        break
        else:
            response = await self.exchange(packet, predicate)
        if len(response) != int.from_bytes(response[17:19], "little") + 21:
            raise RuntimeError("Invalid response length")
        if response[16] != 0:
            raise RuntimeError(f"Operation {major}/{minor} returned {response[16]}; no retry performed")
        return response[19:-2]

    async def check(self, pin):
        self.ensure_capture_ready()
        if self.report["queries"][0].get("text") != "40.16_Main-App-P21NA_112.3":
            raise RuntimeError("Unexpected target firmware")
        attempts = await self.request(4664, 22)
        if len(attempts) != 16:
            raise RuntimeError("Invalid attempt-counter response")
        self.report["pin_attempts_before"] = struct.unpack("<IIII", attempts)[3]
        if self.report["pin_attempts_before"] == 0:
            raise RuntimeError("PIN attempt could block the mower; nothing submitted")
        try:
            self.report["pin_submitted_once"] = True
            await self.request(4664, 4, struct.pack("<H", pin), secret=True)
            self.report["operator_login_level"] = (await self.request(4664, 0)).hex()
            auto = await self.request(5296, 31)
            later = await self.request(5296, 38)
            self.report["auto_apply"] = auto.hex()
            self.report["apply_when_suitable"] = later.hex()
            if auto != b"\0" or later != b"\0":
                raise RuntimeError("Automatic installation is enabled; download check not sent")
            self.ensure_capture_ready()
            self.report["check_sent_utc"] = datetime.now(timezone.utc).isoformat()
            self.report["check_sent_once"] = True
            await self.request(5296, 8)
            self.report["check_accepted"] = True
            self.report["observations"] = []
            for _ in range(6):
                await asyncio.sleep(10)
                state = await self.request(5296, 6)
                version = (await self.request(5296, 9)).rstrip(b"\0").decode("ascii")
                connection = await self.request(5296, 7)
                self.report["observations"].append({"utc": datetime.now(timezone.utc).isoformat(), "state": state.hex(), "version": version, "connection": connection.hex()})
                print("Update state:", state.hex(), "offered version:", version or "none", flush=True)
        finally:
            await self.request(4664, 15)
            self.report["login_level_after_logout"] = (await self.request(4664, 0)).hex()


async def run(args, pin):
    report = {'utc': datetime.now(timezone.utc).isoformat()}
    try:
        device = await BleakScanner.find_device_by_address(args.address, timeout=10)
        if device is None:
            raise RuntimeError("Mower not found")
        async with BleakClient(device, timeout=15, pair=False) as client:
            session = OperatorSession(client)
            session.capture_state = getattr(args, 'capture_state', None)
            await client.start_notify(READ, session.receive)
            try:
                await asyncio.sleep(5)
                await session.read_status(queries=(("node_version", 96, 0),))
                await session.check(pin)
            finally:
                await session.close_link()
                report.update({k:v for k,v in session.report.items() if k not in ("sent_packets", "received_chunks")})
                await client.stop_notify(READ)
    except Exception as error:
        report["error"] = type(error).__name__ + ": " + str(error)
    with args.output.open("x", encoding="utf-8") as target:
        json.dump(report, target, indent=2)
    print("Report saved. " + report.get("error", "Download check finished; no install requested."), flush=True)
    return 2 if report.get("error") else 0


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--address", required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--pin-stdin", action="store_true", help="Receive PIN privately from the local GUI's pipe")
    p.add_argument("--capture-state", type=Path, help="Require the prepared capture to be recording for 30-180 seconds")
    args = p.parse_args()
    if args.output.exists() or not args.output.parent.is_dir():
        p.error("output must be a new file in an existing private directory")
    if args.pin_stdin:
        pin_text = sys.stdin.readline().strip()
    else:
        if not sys.stdin.isatty():
            p.error("Masked PIN entry requires an interactive terminal")
        pin_text = getpass.getpass("Mower PIN (hidden; one attempt): ")
    if not re.fullmatch(r"[0-9]{4}", pin_text):
        p.error("PIN must contain exactly four digits; nothing submitted")
    pin_value = int(pin_text)
    del pin_text
    raise SystemExit(asyncio.run(run(args, pin_value)))
