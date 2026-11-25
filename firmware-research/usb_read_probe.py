"""Read-only USB storage survey and fixed 128-byte flash access probes.

First verifies the owner's Main identity. Probes Main external flash and the
separately version-checked WifiBle node, lists files, and optionally copies only
the package index through non-creating read-only file opens.
No PIN, authentication attempt, erase, reset, installer or firmware write.
"""
import argparse
import asyncio
import hashlib
import json
import struct
from datetime import datetime, timezone
from pathlib import Path

from usb_status import (UsbSession, READS, serial, list_ports, EXPECTED_MAIN,
                        EXPECTED_USB_SERIAL, EXPECTED_MOWER_SERIAL)
from ble_status import frame, valid_frame

EXPECTED_WIFI = "51.1_Wifi-BLE-App_112.1"
MAIN_GETTERS = (
    ("board_type", 4758, 0, b""),
    ("hardware_revision", 4758, 5, b""),
    ("trusted_for_safety_pin", 4664, 8, b""),
    ("fota_available", 5296, 1, b""),
    ("cached_package_version", 4842, 3, b""),
    ("filesystem_available", 4826, 0, b""),
    ("volumes", 4826, 1, b""),
    ("max_file_payload", 4826, 17, b""),
    ("number_of_files", 4826, 18, b""),
    ("volume_zero_info", 4956, 0, b"\0"),
    ("external_flash_sample", 4652, 0, struct.pack("<II", 0, 128)),
)
WIFI_GETTERS = (
    ("filesystem_available", 4826, 0, b""),
    ("application_start", 4638, 11, b""),
    ("application_stop", 4638, 12, b""),
    ("flash_start_sample", 4638, 1, struct.pack("<II", 0, 128)),
)


class UsbProbeSession(UsbSession):
    def __init__(self, handle, node="Main", owner_verified=False):
        super().__init__(handle)
        self.node = node
        self.owner_verified = owner_verified
        self.version_verified = False
        self.listing_handle = None
        self.file_handle = None
        self.report["node"] = node
        self.report["read_probes"] = []

    def check_request(self, packet):
        try:
            super().check_request(packet)
            return
        except ValueError:
            pass
        if not valid_frame(packet) or not self.owner_verified:
            raise ValueError("Probe requires a valid frame and verified owner identity")
        channel = int.from_bytes(packet[4:8], "little")
        payload = packet[10:-2]
        if self.node == "WifiBle" and channel == 0 and packet[8] == 0:
            expected = b"\x14" + self.channel.to_bytes(4, "little") + struct.pack("<I", 51) + b"WifiBle\0"
            if payload == expected:
                return
        if not self.version_verified or channel != self.channel or packet[8] != 1:
            raise ValueError("Probe node/version not verified")
        if len(payload) < 8 or payload[:2] != b"\0\xaf":
            raise ValueError("Unexpected probe payload")
        major, minor, size = struct.unpack("<HHH", payload[2:8])
        data = payload[8:]
        if size != len(data):
            raise ValueError("Invalid probe parameter length")
        getters = MAIN_GETTERS if self.node == "Main" else WIFI_GETTERS
        if any((major, minor, data) == (a, b, p) for _, a, b, p in getters):
            return
        if (major, minor, data) == (4826, 11, b"\0\0") and self.listing_handle is None:
            return
        if major == 4826 and minor in (12, 13) and self.listing_handle is not None and data == self.listing_handle:
            return
        if self.node == "Main" and major == 4826:
            if minor == 2 and self.file_handle is None and data == b"\0\x01\0\0\0System/SwPkg/index.jbor\0":
                return
            if minor == 3 and self.file_handle is not None and data == self.file_handle:
                return
            if minor == 4 and self.file_handle is not None and len(data) == 8 and data[:4] == self.file_handle:
                if 0 < int.from_bytes(data[4:], "little") <= 128:
                    return
        raise ValueError("Request outside fixed USB read probe allowlist")

    async def command(self, major, minor, data=b""):
        packet = frame(self.channel, b"\0\xaf" + struct.pack("<HHH", major, minor, len(data)) + data)
        response = await self.exchange(packet, lambda p: len(p) >= 21
            and p[4:8] == self.channel.to_bytes(4, "little")
            and p[10:16] == b"\x01\xaf" + struct.pack("<HH", major, minor))
        if len(response) != int.from_bytes(response[17:19], "little") + 21:
            raise RuntimeError("Invalid read response length")
        return response[16], response[19:-2]

    async def probe(self, skip_flash=False):
        getters = MAIN_GETTERS if self.node == "Main" else WIFI_GETTERS
        for name, major, minor, parameters in getters:
            if skip_flash and major in (4652, 4638):
                continue
            result, data = await self.command(major, minor, parameters)
            item = {"name": name, "result": result, "payload_hex": data.hex()}
            if result == 0:
                if name in ("external_flash_sample", "flash_start_sample"):
                    if len(data) < 4:
                        raise RuntimeError("Missing flash read count")
                    count = int.from_bytes(data[:4], "little")
                    fixed_size = 244 if self.node == "Main" else 132
                    if not 0 < count <= 128 or len(data) not in (4 + count, fixed_size):
                        raise RuntimeError("Unexpected flash response size")
                    item.update(count=count, sample_hex=data[4:4 + count].hex())
                elif len(data) <= 4:
                    item["value"] = int.from_bytes(data, "little")
                if name == "cached_package_version":
                    item["text"] = data.rstrip(b"\0").decode("ascii", errors="replace")
            self.report["read_probes"].append(item)

    async def list_files(self):
        available = next(p for p in self.report["read_probes"] if p["name"] == "filesystem_available")
        if available.get("result") != 0 or available.get("payload_hex") != "01":
            return
        result, handle = await self.command(4826, 11, b"\0\0")
        self.report["open_listing_result"] = result
        if result != 0:
            return
        if len(handle) != 4:
            raise RuntimeError("Invalid listing handle")
        self.listing_handle = handle
        self.report["files"] = []
        try:
            for _ in range(1000):
                result, data = await self.command(4826, 13, handle)
                if result != 0:
                    self.report["listing_terminal_result"] = result
                    return
                if len(data) < 18 or data[-1] != 0:
                    raise RuntimeError("Invalid listing entry")
                size, checksum, kind, created, modified = struct.unpack("<IIBII", data[:17])
                self.report["files"].append({"size": size, "crc32": checksum,
                    "type": kind, "created": created, "modified": modified,
                    "path": data[17:-1].decode("utf-8", errors="strict")})
            self.report["listing_truncated"] = True
        finally:
            result, _ = await self.command(4826, 12, handle)
            self.report["close_listing_result"] = result
            self.listing_handle = None

    async def read_index_twice(self, destination):
        entries = [f for f in self.report.get("files", [])
                   if f["path"] == "System/SwPkg/index.jbor" and f["type"] == 0]
        if len(entries) != 1 or not 0 < entries[0]["size"] <= 65536:
            raise RuntimeError("Package index not uniquely listed or exceeds bound")
        expected = entries[0]["size"]
        self.report["index_reads"] = []
        for number in (1, 2):
            local = destination.parent / (destination.stem + f"-index-{number}.jbor")
            if local.exists():
                raise RuntimeError("Index destination already exists")
            result, handle = await self.command(4826, 2, b"\0\x01\0\0\0System/SwPkg/index.jbor\0")
            if result != 0 or len(handle) != 4:
                raise RuntimeError(f"Read-only package index open failed: {result}")
            self.file_handle = handle
            content = bytearray()
            try:
                while len(content) < expected:
                    requested = min(128, expected - len(content))
                    result, data = await self.command(4826, 4, handle + struct.pack("<I", requested))
                    if result != 0 or len(data) < 4:
                        raise RuntimeError(f"Package index read failed: {result}")
                    count = int.from_bytes(data[:4], "little")
                    if not 0 < count <= requested or len(data) != count + 4:
                        raise RuntimeError("Package index chunk size differs")
                    content.extend(data[4:])
            finally:
                result, _ = await self.command(4826, 3, handle)
                self.file_handle = None
                self.report["index_close_result"] = result
            if result != 0:
                raise RuntimeError("Package index close failed")
            with local.open("xb") as target:
                target.write(content)
            self.report["index_reads"].append({"path": str(local), "size": len(content),
                "sha256": hashlib.sha256(content).hexdigest()})
        self.report["index_reads_match"] = self.report["index_reads"][0]["sha256"] == self.report["index_reads"][1]["sha256"]
        if not self.report["index_reads_match"]:
            raise RuntimeError("Independent package index reads differ")


async def inspect_node(handle, node, owner_verified, list_only=False, index_destination=None):
    session = UsbProbeSession(handle, node, owner_verified)
    try:
        queries = READS if node == "Main" else (("node_version", 96, 0), ("login_level", 4664, 0))
        await session.read_status(node, 0 if node == "Main" else 51, queries)
        identity = session.report["queries"][0]
        expected = EXPECTED_MAIN if node == "Main" else EXPECTED_WIFI
        if identity.get("result") != 0 or identity.get("text") != expected:
            raise RuntimeError("Node version differs; storage probes skipped")
        if node == "Main":
            owner = next(q for q in session.report["queries"] if q["name"] == "mower_serial")
            if owner.get("result") != 0 or owner.get("value") != EXPECTED_MOWER_SERIAL:
                raise RuntimeError("Owner identity differs; storage probes skipped")
            session.owner_verified = True
        session.version_verified = True
        await session.probe(skip_flash=list_only)
        await session.list_files()
        if node == "Main" and index_destination:
            await session.read_index_twice(index_destination)
    except Exception as error:
        session.report["error"] = type(error).__name__ + ": " + str(error)
    finally:
        await session.close_link()
    return session.report


async def run(args):
    report = {"utc": datetime.now(timezone.utc).isoformat(), "port": args.port,
              "scope": ("Read-only metadata, listings and optional package index copies" if args.list_only
                        else "Fixed 128-byte flash probes and read-only file listings"),
              "nodes": []}
    handle = None
    try:
        matches = [p for p in list_ports.comports() if p.device.upper() == args.port.upper()]
        if len(matches) != 1 or (matches[0].vid, matches[0].pid, matches[0].serial_number) != (0x0483, 0x5740, EXPECTED_USB_SERIAL):
            raise RuntimeError("Identified USB port absent or changed; no port opened")
        handle = serial.Serial(port=None, baudrate=115200, bytesize=8,
                               parity=serial.PARITY_NONE, stopbits=1, timeout=0,
                               write_timeout=2, rtscts=False, dsrdtr=False, xonxoff=False)
        handle.dtr = handle.rts = False
        handle.port = matches[0].device
        handle.open()
        main = await inspect_node(handle, "Main", False, args.list_only,
                                  args.output if args.read_index else None)
        report["nodes"].append(main)
        if main.get("error"):
            raise RuntimeError("Main survey failed; downstream probe skipped")
        report["nodes"].append(await inspect_node(handle, "WifiBle", True, args.list_only))
    except Exception as error:
        report["error"] = type(error).__name__ + ": " + str(error)
    finally:
        if handle is not None:
            handle.close()
            report["port_closed"] = not handle.is_open
        with args.output.open("x", encoding="utf-8") as target:
            json.dump(report, target, indent=2)
            target.write("\n")
    for node in report["nodes"]:
        print(json.dumps({"node": node["node"], "read_probes": node["read_probes"],
            "file_count": len(node.get("files", [])), "error": node.get("error"),
            "unique_paths": len({f["path"] for f in node.get("files", [])}),
            "index_reads": node.get("index_reads"), "index_reads_match": node.get("index_reads_match"),
            "close_link_response": node.get("close_link_response")}, indent=2))
    print(json.dumps({"error": report.get("error"), "port_closed": report.get("port_closed"),
                      "evidence": str(args.output)}))
    return 2 if report.get("error") or any(n.get("error") for n in report["nodes"]) else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--list-only", action="store_true", help="Skip the already-tested flash probes")
    parser.add_argument("--read-index", action="store_true", help="Copy only the package index twice using non-creating read-only opens")
    args = parser.parse_args()
    if args.output.exists() or not args.output.parent.is_dir():
        parser.error("output must be a new file in an existing directory")
    raise SystemExit(asyncio.run(run(args)))
