"""Read versions of nodes already found by LinkManager discovery."""
import argparse
import asyncio
import json
from pathlib import Path
from bleak import BleakClient, BleakScanner
from ble_status import Session, READ


async def run(args):
    report = {"nodes": []}
    try:
        inventory = json.loads(args.inventory.read_text())["nodes"]
        device = await BleakScanner.find_device_by_address(args.address, timeout=10)
        if device is None:
            raise RuntimeError("Mower not found")
        async with BleakClient(device, timeout=15, pair=False) as client:
            for node in inventory:
                session = Session(client)
                await client.start_notify(READ, session.receive)
                try:
                    await asyncio.sleep(0.5)
                    await session.read_status(node["name"], node["type"], (("node_version", 96, 0),))
                except Exception as error:
                    session.report["error"] = type(error).__name__ + ": " + str(error)
                finally:
                    await session.close_link()
                    report["nodes"].append({"name": node["name"], "type": node["type"], **session.report})
                    await client.stop_notify(READ)
    except Exception as error:
        report["error"] = type(error).__name__ + ": " + str(error)
    with args.output.open("x", encoding="utf-8") as target:
        json.dump(report, target, indent=2)
    print(f"Read {len(report['nodes'])} node(s). " + report.get("error", ""))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--address", required=True)
    p.add_argument("--inventory", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    if args.output.exists():
        p.error("output already exists")
    asyncio.run(run(args))
