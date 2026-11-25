"""Install/restore the fixed private-LAN transport experiment through the Pico.

Default is offline validation. This does not implement wireless flashing.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import first_write_host as proven

BASE = Path(__file__).resolve().parent
ROOT = BASE / "private/wireless-update-20261024"
ARTIFACTS = ROOT / "transport-artifacts-v2"
PLAN = ROOT / "preparation-plan.json"
SCRIPT = BASE / "440iq_wifi_transport.tcl"
ORIGINAL_SHA = "5f65b6dc6e3952d911c55f69ef4deac486330fe10622400ca70f72af3d375ea9"
CANDIDATE_SHA = "b59831067d05cc2800c91de6bcbf139263193d41b6fef765bebb4b69de55b8ab"
SECTORS = {7: 0x60000, 21: 0x1A0000, 23: 0x1E0000}
SOURCES = ["wifi_transport_host.py", "440iq_wifi_transport.tcl",
           "prepare_wifi_transport.py", "440iq_private_lan_tls.S",
           "test_wifi_transport_patch.py", "test_wifi_transport_controller.tcl",
           "test_wifi_transport_host.py"]


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def outside_matches(data, original):
    return all(data[start:end] == original[start:end] for start, end in
               ((0, 0x60000), (0x80000, 0x1A0000), (0x1C0000, 0x1E0000)))


def validate_preparation():
    # Reuse the previous sealed tool/config integrity gate, not its candidate.
    proven.validate_preparation()
    plan = json.loads(PLAN.read_text())
    if plan["mode"] != "private-lan-transport-v1" or set(plan["sources"]) != set(SOURCES):
        raise ValueError("Unexpected transport preparation scope")
    for name in SOURCES:
        if sha(BASE / name) != plan["sources"][name]:
            raise ValueError("Prepared source changed: " + name)
    if sha(ARTIFACTS / "manifest.json") != plan["artifact_manifest_sha256"]:
        raise ValueError("Prepared artifact manifest changed")
    manifest = json.loads((ARTIFACTS / "manifest.json").read_text())
    if {s["number"] for s in manifest["sectors"]} != set(SECTORS):
        raise ValueError("Wrong transport sector scope")
    for phase, expected in (("original", ORIGINAL_SHA), ("candidate", CANDIDATE_SHA)):
        full = (ARTIFACTS / f"{phase}-full.bin").read_bytes()
        if len(full) != 0x200000 or hashlib.sha256(full).hexdigest() != expected:
            raise ValueError("Wrong full image: " + phase)
        for sector, offset in SECTORS.items():
            fragment = (ARTIFACTS / f"{phase}-sector-{sector:02d}.bin").read_bytes()
            if len(fragment) != 0x20000 or fragment != full[offset:offset + 0x20000]:
                raise ValueError("Wrong sector artifact")
    return plan


def command(run, mode):
    if mode not in {"install", "restore"}:
        raise ValueError("Unknown operation")
    return [str(proven.EXE), "-s", str(proven.TOOL / "openocd/scripts"), "-s", str(BASE),
            "-f", str(proven.CFG), "-f", str(SCRIPT), "-c",
            f"init; mower_wifi_transport {proven.tcl_path(ARTIFACTS)} {proven.tcl_path(run)} {mode}; shutdown"]


def verify_result(run, mode, log):
    run = Path(run)
    phase = "candidate" if mode == "install" else "original"
    expected = CANDIDATE_SHA if mode == "install" else ORIGINAL_SHA
    lines = log.splitlines()
    marker = "WIFI_TRANSPORT_CANDIDATE_INSTALLED_BYTE_FOR_BYTE" if mode == "install" else "ORIGINAL_RESTORED_BYTE_FOR_BYTE"
    required = [marker, "WIFI_TRANSPORT_DEBUG_SETTINGS_RESTORED", "WIFI_TRANSPORT_OPERATION_COMPLETE",
                f"{phase} FULL_IMAGE_EXACT_BEFORE_BOOT", f"{phase} APPLICATION_STARTED",
                f"{phase} POST_BOOT_IMAGE_EXACT", f"{phase} PHASE_COMPLETE"]
    if any(lines.count(m) != 1 for m in required) or "RESTORE_REQUIRED_KEEP_POWER_AND_PICO_CONNECTED" in lines:
        raise ValueError("Missing completion evidence or restoration required")
    checked = {}
    for suffix in ("before-boot", "after-boot"):
        p = run / f"{phase}-{suffix}.bin"
        if p.stat().st_size != 0x200000 or sha(p) != expected:
            raise ValueError("Full image readback mismatch")
        checked[p.name] = sha(p)
    before_path = run / f"{phase}-before.bin"
    before = before_path.read_bytes()
    original = (ARTIFACTS / "original-full.bin").read_bytes()
    if len(before) != 0x200000 or not outside_matches(before, original):
        raise ValueError("Preimage changed outside approved sectors")
    if mode == "install" and sha(before_path) != ORIGINAL_SHA:
        raise ValueError("Install preimage is not the original firmware")
    checked[before_path.name] = sha(before_path)
    sequence = []
    for sector, offset in SECTORS.items():
        reference = ARTIFACTS / f"{phase}-sector-{sector:02d}.bin"
        if before[offset:offset + 0x20000] != reference.read_bytes():
            sequence.append(f"{phase} ERASE_AND_WRITE_SECTOR {sector}")
            p = run / f"{phase}-sector-{sector:02d}-readback.bin"
            if p.stat().st_size != 0x20000 or sha(p) != sha(reference):
                raise ValueError("Sector readback mismatch")
            checked[p.name] = sha(p)
    if [line for line in lines if " ERASE_AND_WRITE_SECTOR " in line] != sequence:
        raise ValueError("Unexpected sector-write sequence")
    if [line for line in lines if line.startswith("CONTROLLED_RESET ")] != ["CONTROLLED_RESET 1 init", "CONTROLLED_RESET 2 halt"]:
        raise ValueError("Unexpected reset sequence")
    return checked


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--owner-ready", action="store_true")
    parser.add_argument("--mode", choices=("install", "restore"), default="install")
    args = parser.parse_args(argv)
    plan = validate_preparation()
    if not args.execute:
        print("OFFLINE_TRANSPORT_PREPARATION_VERIFIED_NO_USB_OR_MOWER_ACCESS")
        return 0
    if not args.owner_ready:
        raise ValueError("Fresh owner power/wiring readiness is required")
    inventory = proven.probe_inventory()
    validate_preparation()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    run = ROOT / f"live-{stamp}-{args.mode}"
    run.mkdir()
    record = {"status": "STARTING", "mode": args.mode, "preparation": plan,
              "usb_inventory": inventory, "limits": "VTOR startup and exact image checks do not establish Wi-Fi connectivity or wireless firmware installation. Owner screen check required."}

    def save():
        (run / "result.json").write_text(json.dumps(record, indent=2) + "\n")

    save()
    print("RUN_DIRECTORY=" + str(run), flush=True)
    with (run / "openocd.log").open("wb") as output:
        process = subprocess.Popen(command(run, args.mode), cwd=BASE, stdout=output, stderr=subprocess.STDOUT,
                                   creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
        record.update(status="RUNNING_KEEP_POWER_AND_PICO_CONNECTED", openocd_pid=process.pid)
        save()
        # No timeout, forced termination, retries or automatic restoration after erase.
        code = process.wait()
    log_path = run / "openocd.log"
    log = log_path.read_text(errors="replace")
    record.update(native_exit_code=code, log_sha256=sha(log_path), finished_utc=datetime.now(timezone.utc).isoformat())
    try:
        if code:
            raise ValueError("Native operation failed; inspect evidence before any restoration")
        record["verified_readbacks"] = verify_result(run, args.mode, log)
        record["status"] = "TRANSPORT_CANDIDATE_INSTALLED_SCREEN_CHECK_PENDING" if args.mode == "install" else "ORIGINAL_RESTORED_SCREEN_CHECK_PENDING"
        save()
        print(record["status"], flush=True)
        return 0
    except Exception as error:
        record.update(status="STOPPED_REVIEW_REQUIRED_KEEP_POWER_AND_PICO_CONNECTED", error=str(error))
        save()
        print(record["status"] + ": " + str(error), flush=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
