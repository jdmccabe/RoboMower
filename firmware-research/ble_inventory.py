"""Discover Husqvarna advertisements and optionally read two identity values.

No pairing, notifications, control writes, or firmware operations. Addresses and
raw identity values stay in the requested local report. Requires bleak.
"""

import argparse
import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path

from bleak import BleakClient, BleakScanner

COMPANY_ID = 0x0426
SERVICE = "98bd0001-0b0e-421a-84e5-ddbf75dc6de4"
READABLE_IDENTITY = {
    "00002a00-0000-1000-8000-00805f9b34fb": "device_name",
    "98bd0004-0b0e-421a-84e5-ddbf75dc6de4": "protocol_descriptor",
}


async def collect(args):
    report = {"utc": datetime.now(timezone.utc).isoformat(), "devices": []}
    discovered = await BleakScanner.discover(timeout=args.timeout, return_adv=True)
    candidates = []
    for device, advertisement in discovered.values():
        if COMPANY_ID in advertisement.manufacturer_data or SERVICE in advertisement.service_uuids:
            entry = {
                "address": device.address,
                "name": advertisement.local_name or device.name,
                "rssi": advertisement.rssi,
                "service_uuids": advertisement.service_uuids,
                "manufacturer_data": {
                    str(key): value.hex()
                    for key, value in advertisement.manufacturer_data.items()
                },
            }
            report["devices"].append(entry)
            candidates.append((device, entry))
    print(f"Found {len(candidates)} Husqvarna candidate(s).")
    if args.address:
        matches = [(device, entry) for device, entry in candidates
                   if device.address.casefold() == args.address.casefold()]
        if len(matches) != 1:
            report["probe_error"] = "Requested address was not uniquely found in this scan."
        else:
            device, entry = matches[0]
            try:
                async with BleakClient(device, timeout=15.0, pair=False) as client:
                    entry["services"] = []
                    entry["identity"] = {}
                    for service in client.services:
                        entry["services"].append({
                            "uuid": service.uuid,
                            "characteristics": [
                                {"uuid": char.uuid, "properties": char.properties}
                                for char in service.characteristics
                            ],
                        })
                        for char in service.characteristics:
                            if char.uuid in READABLE_IDENTITY and "read" in char.properties:
                                key = READABLE_IDENTITY[char.uuid]
                                try:
                                    value = bytes(await asyncio.wait_for(
                                        client.read_gatt_char(char), timeout=10.0))
                                    entry["identity"][key] = {
                                        "hex": value.hex(),
                                        "text": value.rstrip(b"\0").decode("utf-8", errors="replace"),
                                    }
                                except Exception as error:
                                    entry["identity"][key] = {"error": str(error)}
            except Exception as error:
                report["probe_error"] = str(error)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--address", help="Explicit candidate address to probe; otherwise scan only")
    parser.add_argument("--timeout", type=float, default=15.0)
    parser.add_argument("--output", type=Path, required=True, help="New private JSON report")
    args = parser.parse_args()
    if not 1 <= args.timeout <= 60:
        parser.error("timeout must be between 1 and 60 seconds")
    if args.output.exists():
        parser.error("output already exists; choose a new report filename")
    report = asyncio.run(collect(args))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as target:
        json.dump(report, target, indent=2)
        target.write("\n")
    print(f"Saved report to {args.output}")
    if "probe_error" in report:
        print("Probe did not complete; see private report.")
        raise SystemExit(2)


if __name__ == "__main__":
    main()
