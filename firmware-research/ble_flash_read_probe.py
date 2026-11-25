"""One read-only WifiBle flash access test, optionally with service login.

Reads application bounds and at most 128 bytes at flash offset zero. The exact
installed node version must match first. No arbitrary address/command input.
Service mode uses one recovered vendor-key login, then logs out. No PIN or
advanced login, settings change, erase, programming or reset operation.
"""
import argparse
import asyncio
import json
import struct
from pathlib import Path
from bleak import BleakClient, BleakScanner
from ble_status import Session, READ, frame
from ble_service_read import ServiceSession, service_key
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding

EXPECTED = "51.1_Wifi-BLE-App_112.1"


class FlashReadSession(Session):
    async def inspect_flash(self):
        identity = self.report["queries"][0]
        if identity.get("result") != 0 or identity.get("text") != EXPECTED:
            raise RuntimeError("Unexpected WifiBle firmware; no flash requests sent")
        operations = (("application_start", 11, b""),
                      ("application_stop", 12, b""),
                      ("flash_start_sample", 1, struct.pack("<II", 0, 128)))
        self.report["flash_queries"] = []
        for name, minor, parameters in operations:
            request = frame(self.channel, b"\0\xaf" + struct.pack("<HHH", 4638, minor, len(parameters)) + parameters)
            response = await self.exchange(request, lambda p: len(p) >= 21
                and p[4:8] == self.channel.to_bytes(4, "little")
                and p[10:16] == b"\x01\xaf" + struct.pack("<HH", 4638, minor))
            if len(response) != int.from_bytes(response[17:19], "little") + 21:
                raise RuntimeError("Invalid response length")
            data = response[19:-2]
            item = {"name": name, "result": response[16]}
            self.report["flash_queries"].append(item)
            if response[16] != 0:
                continue
            if minor in (11, 12):
                if len(data) != 4:
                    raise RuntimeError("Invalid application-bound response")
                item["address"] = int.from_bytes(data, "little")
            else:
                if len(data) < 4:
                    raise RuntimeError("Missing flash read length")
                count = int.from_bytes(data[:4], "little")
                if not 0 < count <= 128 or len(data) not in (4 + count, 132):
                    raise RuntimeError("Invalid flash sample length")
                item.update(offset=0, count=count, sample_hex=data[4:4+count].hex())


class ServiceFlashSession(FlashReadSession):
    command = ServiceSession.command

    async def inspect_with_service(self, source):
        if self.report["queries"][0].get("text") != EXPECTED:
            raise RuntimeError("Unexpected WifiBle firmware")
        key = service_key(source)
        try:
            challenge = await self.command(4664, 10, b"\x02")
            if len(challenge) != 36:
                raise RuntimeError("Invalid challenge length")
            self.report["service_key_id"] = int.from_bytes(challenge[:4], "little")
            if self.report["service_key_id"] != 2:
                raise RuntimeError("Requested key unavailable; no response submitted")
            signature = key.sign(challenge[4:], padding.PKCS1v15(), hashes.SHA256())
            key.public_key().verify(signature, challenge[4:], padding.PKCS1v15(), hashes.SHA256())
            self.report["service_response_submitted_once"] = True
            accepted = await self.command(4664, 11, signature)
            if accepted != b"\x01":
                raise RuntimeError("Service login rejected; no retry")
            level = await self.command(4664, 0)
            self.report["service_login_level"] = level.hex()
            if level != b"\x02":
                raise RuntimeError("Unexpected authenticated level")
            await self.inspect_flash()
        finally:
            try:
                await self.command(4664, 15)
            except RuntimeError as error:
                self.report["logout_error"] = str(error)
            self.report["login_level_after_logout"] = (await self.command(4664, 0)).hex()


async def service_precheck(client, report):
    session = Session(client)
    await client.start_notify(READ, session.receive)
    try:
        await asyncio.sleep(5)
        await session.read_status(queries=(("node_version",96,0),("remaining_attempts",4664,22)))
        identity, counter = session.report["queries"]
        if identity.get("text") != "40.16_Main-App-P21NA_112.3" or counter["result"] != 0:
            raise RuntimeError("Service-attempt precheck failed")
        data = bytes.fromhex(counter["payload_hex"])
        if len(data) != 16 or struct.unpack("<IIII",data)[1] == 0:
            raise RuntimeError("No service attempts available; no login sent")
        return struct.unpack("<IIII", data)[1]
    finally:
        await session.close_link()
        report["precheck"] = session.report
        await client.stop_notify(READ)


async def run(args):
    report = {"node": "WifiBle", "read_limit": 128, "flash_offset": 0}
    try:
        device = await BleakScanner.find_device_by_address(args.address, timeout=10)
        if device is None:
            raise RuntimeError("Mower not found")
        async with BleakClient(device, timeout=15, pair=False) as client:
            if args.vendor_source:
                report["service_attempts_before"] = await service_precheck(client, report)
            session = ServiceFlashSession(client) if args.vendor_source else FlashReadSession(client)
            await client.start_notify(READ, session.receive)
            try:
                await asyncio.sleep(5)
                await session.read_status("WifiBle", 51, (("node_version",96,0),("login_level",4664,0)))
                if args.vendor_source:
                    await session.inspect_with_service(args.vendor_source)
                else:
                    await session.inspect_flash()
            finally:
                await session.close_link()
                report.update({k:v for k,v in session.report.items() if k not in ("sent_packets","received_chunks")})
                await client.stop_notify(READ)
    except Exception as error:
        report["error"] = type(error).__name__ + ": " + str(error)
    with args.output.open("x", encoding="utf-8") as target:
        json.dump(report, target, indent=2)
    print("Read-only flash access report saved.")


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--address",required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--vendor-source",type=Path,help="Opt into one vendor service login before the same bounded read test")
    args=p.parse_args()
    if args.output.exists() or not args.output.parent.is_dir():
        p.error("output must be a new file in an existing directory")
    asyncio.run(run(args))
