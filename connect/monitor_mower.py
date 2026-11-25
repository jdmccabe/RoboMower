"""Record privacy-safe mower state samples to find intermittent restrictions."""
import argparse
import getpass
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from automower import ApiError, Client, identifier


def snapshot(response):
    attrs = response["data"]["attributes"]
    mower = attrs.get("mower", {})
    planner = attrs.get("planner", {})
    battery = attrs.get("battery", {})
    metadata = attrs.get("metadata", {})
    return {
        "observedUtc": datetime.now(timezone.utc).isoformat(),
        "connected": metadata.get("connected"),
        "statusTimestamp": metadata.get("statusTimestamp"),
        "batteryPercent": battery.get("batteryPercent"),
        "remainingChargingTime": battery.get("remainingChargingTime"),
        "mode": mower.get("mode"),
        "activity": mower.get("activity"),
        "state": mower.get("state"),
        "errorCode": mower.get("errorCode"),
        "errorCodeTimestamp": mower.get("errorCodeTimestamp"),
        "inactiveReason": mower.get("inactiveReason"),
        "isErrorConfirmable": mower.get("isErrorConfirmable"),
        "nextStartTimestamp": planner.get("nextStartTimestamp"),
        "override": planner.get("override"),
        "restrictedReason": planner.get("restrictedReason"),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mower_id")
    parser.add_argument("--samples", type=int, default=60,
                        help="Number of samples to record (default: 60)")
    parser.add_argument("--interval", type=int, default=60,
                        help="Seconds between samples (default: 60)")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.samples < 1 or args.interval < 1:
        parser.error("--samples and --interval must be positive integers")

    key = os.environ.get("HUSQVARNA_CLIENT_ID") or input("Application key: ").strip()
    secret = os.environ.get("HUSQVARNA_CLIENT_SECRET") or getpass.getpass("Application secret: ")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    output = args.output or Path(__file__).parent / "private" / "diagnostics" / f"mower-state-{stamp}.ndjson"
    output.parent.mkdir(parents=True, exist_ok=True)

    client = Client(key, secret)
    mower_id = identifier(args.mower_id)
    counts = {}
    try:
        with output.open("x", encoding="utf-8") as stream:
            for index in range(args.samples):
                item = snapshot(client.mower(mower_id))
                stream.write(json.dumps(item, separators=(",", ":")) + "\n")
                stream.flush()
                key_tuple = (item["state"], item["restrictedReason"], item["errorCode"])
                counts[str(key_tuple)] = counts.get(str(key_tuple), 0) + 1
                print(json.dumps(item, indent=2))
                if index + 1 < args.samples:
                    time.sleep(args.interval)
    except (ApiError, OSError, ValueError, KeyError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    finally:
        try:
            client.close()
        except ApiError:
            print("Token revocation failed; it will expire automatically.", file=sys.stderr)

    print(json.dumps({"output": str(output.resolve()), "samples": args.samples,
                      "state_counts": counts}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
