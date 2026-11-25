"""List the paired owner's 112.3 mower filesystem using verified read operations."""
import argparse
import asyncio
import json
import struct
import hashlib
from pathlib import Path

from bleak import BleakClient, BleakScanner
from ble_status import Session, READ, frame

EXPECTED_NODE = "40.16_Main-App-P21NA_112.3"
NODE_VERSIONS = {"Main": EXPECTED_NODE, "WifiBle": "51.1_Wifi-BLE-App_112.1"}


class FilesSession(Session):
    expected_node = EXPECTED_NODE
    async def filesystem(self, minor, data=b""):
        if minor not in (0, 1, 2, 3, 4, 11, 12, 13):
            raise ValueError("Operation outside filesystem read allowlist")
        if minor == 2 and data[:5] != b"\0\x01\0\0\0":
            raise ValueError("Only read-only, non-creating file opens are allowed")
        payload = b"\x00\xaf" + struct.pack("<HHH", 4826, minor, len(data)) + data
        response = await self.exchange(frame(self.channel, payload), lambda p:
            len(p) >= 21 and p[4:8] == self.channel.to_bytes(4, "little")
            and p[10:16] == b"\x01\xaf" + struct.pack("<HH", 4826, minor))
        if len(response) != int.from_bytes(response[17:19], "little") + 21:
            raise RuntimeError("Invalid filesystem response length")
        return response[16], response[19:-2]

    async def list_files(self):
        node = next(q for q in self.report["queries"] if q["name"] == "node_version")
        if node.get("result") != 0 or node.get("text") != self.expected_node:
            raise RuntimeError("Firmware differs from the inspected filesystem schema")
        result, data = await self.filesystem(0)
        self.report["filesystem_available"] = {"result": result, "data": data.hex()}
        if result != 0 or data != b"\x01":
            return
        result, data = await self.filesystem(1)
        self.report["volumes"] = {"result": result, "data": data.hex()}
        if result != 0:
            return
        # Empty path lists all entries, matching the vendor G4.FileSystem code.
        result, data = await self.filesystem(11, b"\0\0")
        self.report["open_listing_result"] = result
        if result != 0:
            return
        if len(data) != 4:
            raise RuntimeError("Invalid listing handle")
        handle = data
        entries = self.report["files"] = []
        try:
            for _ in range(1000):
                result, data = await self.filesystem(13, handle)
                if result != 0:
                    self.report["listing_terminal_result"] = result
                    return
                if len(data) < 18 or data[-1] != 0:
                    raise RuntimeError("Invalid file listing entry")
                size, checksum, kind, created, modified = struct.unpack("<IIBII", data[:17])
                entries.append({"size": size, "crc32": checksum, "type": kind,
                                "created": created, "modified": modified,
                                "path": data[17:-1].decode("utf-8", errors="strict")})
            self.report["listing_truncated"] = True
        finally:
            result, _ = await self.filesystem(12, handle)
            self.report["close_listing_result"] = result

    async def read_file(self, path, expected_size, output):
        node = next(q for q in self.report["queries"] if q["name"] == "node_version")
        if node.get("result") != 0 or node.get("text") != self.expected_node:
            raise RuntimeError("Unexpected firmware")
        if expected_size > 16 * 1024 * 1024 or expected_size < 0:
            raise ValueError("File size exceeds readback limit")
        result, handle = await self.filesystem(2, b"\0\x01\0\0\0" + path.encode("ascii") + b"\0")
        if result != 0 or len(handle) != 4:
            raise RuntimeError(f"Read-only file open failed: {result}")
        content = bytearray()
        try:
            while len(content) < expected_size:
                result, data = await self.filesystem(4, handle + struct.pack("<I", min(128, expected_size - len(content))))
                if result != 0 or len(data) < 4:
                    raise RuntimeError(f"File read failed: {result}")
                count = int.from_bytes(data[:4], "little")
                if count != len(data) - 4 or count == 0 or len(content) + count > expected_size:
                    raise RuntimeError("File read length mismatch")
                content.extend(data[4:])
        finally:
            result, _ = await self.filesystem(3, handle)
            self.report["close_file_result"] = result
        if result != 0:
            raise RuntimeError("File close failed")
        with output.open("xb") as target:
            target.write(content)
        self.report["download"] = {"mower_path": path, "size": len(content),
                                   "sha256": hashlib.sha256(content).hexdigest(), "local_path": str(output)}


async def run(args):
    report = {}
    try:
        device = await BleakScanner.find_device_by_address(args.address, timeout=10)
        if device is None:
            raise RuntimeError("Mower not found")
        async with BleakClient(device, timeout=15, pair=False) as client:
            session = FilesSession(client)
            session.expected_node = NODE_VERSIONS[args.node]
            session.report["node"] = args.node
            await client.start_notify(READ, session.receive)
            try:
                await asyncio.sleep(5)
                if args.node == "Main":
                    await session.read_status()
                else:
                    await session.read_status(args.node, 51, (("node_version", 96, 0),))
                if args.read_path:
                    listing = json.loads(args.listing.read_text(encoding="utf-8"))
                    matches = [f for f in listing["files"] if f["path"] == args.read_path and f["type"] == 0]
                    if len(matches) != 1:
                        raise ValueError("File not uniquely found in existing mower listing")
                    await session.read_file(args.read_path, matches[0]["size"], args.destination)
                else:
                    await session.list_files()
            finally:
                await session.close_link()
                report.update(session.report)
                await client.stop_notify(READ)
    except Exception as error:
        report["error"] = type(error).__name__ + ": " + str(error)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as target:
        json.dump(report, target, indent=2)
    print(f"Listed {len(report.get('files', []))} entries. " + report.get("error", "Report saved."))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--address", required=True)
    parser.add_argument("--node", choices=NODE_VERSIONS, default="Main")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--read-path")
    parser.add_argument("--listing", type=Path)
    parser.add_argument("--destination", type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("output already exists")
    if args.read_path and (not args.listing or not args.destination or args.destination.exists()):
        parser.error("read-path requires an existing listing and a new destination file")
    asyncio.run(run(args))
