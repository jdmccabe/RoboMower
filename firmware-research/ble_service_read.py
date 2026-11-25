"""Read board inventory and FOTA host using the vendor's local service login.

One service authentication attempt only; no PIN guesses or advanced login.
The proprietary key is read in memory from the owner's recovered updater and
is never embedded here or printed. This script cannot program firmware.
"""
import argparse
import asyncio
import json
import re
import struct
from pathlib import Path
from bleak import BleakClient, BleakScanner
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from ble_status import Session, READ, frame


def service_key(source):
    """Legacy vendor-key access is not included in the public distribution."""
    raise RuntimeError("Vendor Service authentication is unavailable; use normal owner authorization.")


class ServiceSession(Session):
    async def command(self, major, minor, data=b""):
        allowed = {(4664, 0), (4664, 10), (4664, 11), (4664, 15), (4664, 22),
                   (5296, 5), (5296, 6), (5296, 8), (5296, 9), (5296, 31), (5296, 38),
                   (5794, 0), (5794, 1), (5794, 2), (5794, 3), (5794, 4), (5794, 8)}
        if (major, minor) not in allowed:
            raise ValueError("Not in the service-read allowlist")
        if (major, minor) == (4664, 10) and data != b"\x02":
            raise ValueError("Only service-level authentication is implemented")
        request = frame(self.channel, b"\0\xaf" + struct.pack("<HHH", major, minor, len(data)) + data)
        response = await self.exchange(request, lambda p:
            len(p) >= 21 and p[4:8] == self.channel.to_bytes(4, "little")
            and p[10:16] == b"\x01\xaf" + struct.pack("<HH", major, minor))
        if len(response) != int.from_bytes(response[17:19], "little") + 21:
            raise RuntimeError("Invalid response length")
        if response[16] != 0:
            raise RuntimeError(f"Read/authentication operation {major}/{minor} returned {response[16]}")
        return response[19:-2]

    async def inspect(self, key, inventory_only=False, check_update=False):
        if self.report["queries"][0].get("text") != "40.16_Main-App-P21NA_112.3":
            raise RuntimeError("Unexpected target firmware")
        count_data = await self.command(5794, 1)
        count = int.from_bytes(count_data, "little")
        self.report["node_count_before_refresh"] = count
        if len(count_data) == 4 and count == 0:
            # Refresh the SystemNodeInfo inventory cache; no firmware operation.
            await self.command(5794, 0)
            await asyncio.sleep(5)
            count_data = await self.command(5794, 1)
            count = int.from_bytes(count_data, "little")
            self.report["node_count_after_refresh"] = count
        if len(count_data) != 4 or not 1 <= count <= 32:
            raise RuntimeError("Unexpected node inventory count")
        self.report["board_inventory"] = []
        for index in range(count):
            arg = struct.pack("<I", index)
            name = (await self.command(5794, 3, arg)).rstrip(b"\0").decode("ascii")
            kind = int.from_bytes(await self.command(5794, 2, arg), "little")
            board = await self.command(5794, 4, arg)
            if len(board) != 2:
                raise RuntimeError("Invalid board type response")
            serial = (await self.command(5794, 8, arg)).rstrip(b"\0").decode("ascii")
            self.report["board_inventory"].append({"name": name, "node_type": kind, "board_type": f"{board[1]}.{board[0]}", "serial_number": serial})
        if inventory_only:
            return
        remaining = await self.command(4664, 22)
        if len(remaining) != 16:
            raise RuntimeError("Invalid remaining-attempts response")
        attempts = struct.unpack("<IIII", remaining)
        self.report["service_attempts_before"] = attempts[1]
        if attempts[1] == 0:
            raise RuntimeError("No service authentication attempt available without login-block risk")
        challenge = await self.command(4664, 10, b"\x02")
        if len(challenge) != 36:
            raise RuntimeError("Unexpected challenge format")
        key_id = int.from_bytes(challenge[:4], "little")
        self.report["service_key_id"] = key_id
        if key_id != 2:
            raise RuntimeError("Mower did not request the recovered vendor service key; no response attempted")
        signature = key.sign(challenge[4:], padding.PKCS1v15(), hashes.SHA256())
        key.public_key().verify(signature, challenge[4:], padding.PKCS1v15(), hashes.SHA256())
        authenticated = await self.command(4664, 11, signature)
        self.report["service_authenticated"] = authenticated == b"\x01"
        if authenticated != b"\x01":
            raise RuntimeError("Mower rejected the single service-login attempt")
        try:
            self.report["service_login_level"] = (await self.command(4664, 0)).hex()
            host = await self.command(5296, 5)
            if len(host) != 102:
                raise RuntimeError("Unexpected FOTA host format")
            self.report["fota_host"] = host[:100].rstrip(b"\0").decode("ascii")
            self.report["fota_port"] = int.from_bytes(host[100:], "little")
            if check_update:
                auto_apply = await self.command(5296, 31)
                apply_when_suitable = await self.command(5296, 38)
                self.report["auto_apply"] = auto_apply.hex()
                self.report["apply_when_suitable"] = apply_when_suitable.hex()
                if auto_apply != b"\0" or apply_when_suitable != b"\0":
                    self.report["check_skipped"] = "Automatic installation is enabled or its state is unrecognized."
                else:
                    self.report["check_update_sent"] = True
                    await self.command(5296, 8)
                    self.report["check_update_accepted"] = True
                    await asyncio.sleep(10)
                    self.report["fota_state_after_check"] = (await self.command(5296, 6)).hex()
                    self.report["fota_version_after_check"] = (await self.command(5296, 9)).rstrip(b"\0").decode("ascii")
        finally:
            await self.command(4664, 15)
            self.report["login_level_after_logout"] = (await self.command(4664, 0)).hex()


async def run(args):
    key = None if args.inventory_only else service_key(args.vendor_source)
    report = {}
    try:
        device = await BleakScanner.find_device_by_address(args.address, timeout=10)
        if device is None:
            raise RuntimeError("Mower not found")
        async with BleakClient(device, timeout=15, pair=False) as client:
            session = ServiceSession(client)
            await client.start_notify(READ, session.receive)
            try:
                await asyncio.sleep(5)
                await session.read_status(queries=(("node_version", 96, 0),))
                await session.inspect(key, args.inventory_only, args.check_update)
            finally:
                await session.close_link()
                report.update({k:v for k,v in session.report.items() if k not in ("sent_packets", "received_chunks")})
                await client.stop_notify(READ)
    except Exception as error:
        report["error"] = type(error).__name__ + ": " + str(error)
    with args.output.open("x", encoding="utf-8") as target:
        json.dump(report, target, indent=2)
    print("Service diagnostic report saved. " + report.get("error", ""))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--address", required=True)
    p.add_argument("--vendor-source", type=Path)
    p.add_argument("--inventory-only", action="store_true")
    p.add_argument("--check-update", action="store_true", help="One download check only if both automatic-install flags are off")
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    if args.output.exists():
        p.error("output already exists")
    if not args.inventory_only and not args.vendor_source:
        p.error("vendor-source is required for service login")
    asyncio.run(run(args))
