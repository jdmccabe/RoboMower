"""Read advanced-authentication key IDs; never answer a challenge or read PINs.

Only opens temporary links, reads authentication metadata, requests one
challenge per selected node, and logs out. Cannot write flash or sign a login.
"""
import argparse
import asyncio
import json
import struct
from pathlib import Path
from bleak import BleakClient, BleakScanner
from ble_status import Session, READ, frame

NODES = {"Main": (0, "40.16_Main-App-P21NA_112.3"),
         "WifiBle": (51, "51.1_Wifi-BLE-App_112.1")}


class ProbeSession(Session):
    async def request(self, minor, data=b""):
        if minor not in (0, 10, 15, 22) or (minor == 10 and data != b"\x03"):
            raise ValueError("Not an authentication-metadata operation")
        packet = frame(self.channel, b"\0\xaf" + struct.pack("<HHH", 4664, minor, len(data)) + data)
        response = await self.exchange(packet, lambda p: len(p) >= 21
            and p[4:8] == self.channel.to_bytes(4, "little")
            and p[10:16] == b"\x01\xaf" + struct.pack("<HH", 4664, minor))
        if len(response) != int.from_bytes(response[17:19], "little") + 21:
            raise RuntimeError("Invalid response length")
        if minor == 15:
            self.report["logout_result"] = response[16]
            # A challenge alone grants no login. Some nodes return InvalidValue
            # when logging out an unauthenticated link; verify level explicitly.
            if response[16] == 1:
                return b""
        if response[16] != 0:
            raise RuntimeError(f"Authentication metadata {minor} returned {response[16]}")
        return response[19:-2]

    async def inspect(self, node):
        if self.report["queries"][0].get("text") != NODES[node][1]:
            raise RuntimeError("Unexpected firmware")
        if node == "Main":
            remaining = await self.request(22)
            if len(remaining) != 16:
                raise RuntimeError("Invalid attempt-counter length")
            self.report["advanced_attempts_before"] = struct.unpack("<IIII", remaining)[2]
            if self.report["advanced_attempts_before"] == 0:
                raise RuntimeError("No advanced attempts available; challenge not requested")
        try:
            challenge = await self.request(10, b"\x03")
            if len(challenge) != 36:
                raise RuntimeError("Invalid challenge length")
            self.report["requested_level"] = 3
            self.report["key_id"] = int.from_bytes(challenge[:4], "little")
            self.report["response_submitted"] = False
            del challenge
        finally:
            await self.request(15)
            self.report["login_level_after_logout"] = (await self.request(0)).hex()
            if node == "Main":
                remaining = await self.request(22)
                self.report["advanced_attempts_after"] = struct.unpack("<IIII", remaining)[2]


async def run(args):
    report = {"node": args.node}
    try:
        device = await BleakScanner.find_device_by_address(args.address, timeout=10)
        if device is None:
            raise RuntimeError("Mower not found")
        async with BleakClient(device, timeout=15, pair=False) as client:
            session = ProbeSession(client)
            await client.start_notify(READ, session.receive)
            try:
                await asyncio.sleep(5)
                await session.read_status(args.node, NODES[args.node][0], (("node_version",96,0),))
                await session.inspect(args.node)
            finally:
                await session.close_link()
                report.update({k:v for k,v in session.report.items() if k not in ("sent_packets","received_chunks")})
                await client.stop_notify(READ)
    except Exception as error:
        report["error"] = type(error).__name__ + ": " + str(error)
    with args.output.open("x", encoding="utf-8") as target:
        json.dump(report, target, indent=2)
    print("Access metadata saved; no challenge response submitted.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--address",required=True)
    parser.add_argument("--node",choices=NODES,default="Main")
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    if args.output.exists() or not args.output.parent.is_dir():
        parser.error("output must be a new file in an existing directory")
    asyncio.run(run(args))
