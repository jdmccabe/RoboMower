"""Read-only LinkManager discovery, using the vendor LinkManager v5 definition."""
import argparse
import asyncio
import json
import secrets
from pathlib import Path
from bleak import BleakClient, BleakScanner
from ble_status import Session, READ, WRITE, frame


async def run(args):
    report = {"nodes": []}
    try:
        device = await BleakScanner.find_device_by_address(args.address, timeout=10)
        if device is None:
            raise RuntimeError("Mower not found")
        async with BleakClient(device, timeout=15, pair=False) as client:
            session = Session(client)
            await client.start_notify(READ, session.receive)
            try:
                await asyncio.sleep(5)
                trace = secrets.randbelow(0x7FFFFFFE) + 1
                request = frame(0, b"\x12" + trace.to_bytes(4, "little"), linked=0)
                await client.write_gatt_char(WRITE, request, response=False)
                try:
                    async with asyncio.timeout(8):
                        while True:
                            packet = await session.queue.get()
                            if len(packet) >= 22 and packet[10] == 19 and int.from_bytes(packet[11:15], "little") == trace:
                                report["nodes"].append({"type": int.from_bytes(packet[15:19], "little"),
                                                        "name": packet[19:-2].rstrip(b"\0").decode("ascii"),
                                                        "raw": packet.hex()})
                except TimeoutError:
                    pass
                report["raw_chunks"] = session.report["received_chunks"]
            finally:
                await client.stop_notify(READ)
    except Exception as error:
        report["error"] = type(error).__name__ + ": " + str(error)
    with args.output.open("x", encoding="utf-8") as target:
        json.dump(report, target, indent=2)
    print(f"Discovered {len(report['nodes'])} nodes. " + report.get("error", ""))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--address", required=True)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    if args.output.exists():
        p.error("output already exists")
    asyncio.run(run(args))
