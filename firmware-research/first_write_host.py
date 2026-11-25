"""Fixed diagnostic write/restore controller. Default is offline validation only."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys

from prepare_first_write import CANDIDATE_SHA, ORIGINAL_SHA, SECTORS, SIZE, verify_bundle

BASE = Path(__file__).resolve().parent
ROOT = BASE / "private/first-write-test-20261023"
ARTIFACTS = ROOT / "artifacts"
PLAN = ROOT / "execution-plan.json"
TOOL = BASE / "tools/official-debugprobe-20261022/xpack-openocd-0.12.0-7"
EXE = TOOL / "bin/openocd.exe"
CFG = BASE / "440iq_cortex_m_staged.cfg"
SCRIPT = BASE / "440iq_first_write_test.tcl"
PINNED_FILES = [
    "first_write_host.py", "prepare_first_write.py", "440iq_first_write_test.tcl",
    "440iq_cortex_m_staged.cfg", "test_prepare_first_write.py",
    "test_first_write_host.py", "test_440iq_first_write.tcl", "run_first_write_offline_tests.py",
    *[f"tools/official-debugprobe-20261022/xpack-openocd-0.12.0-7/bin/{name}"
      for name in ["openocd.exe", "libusb-1.0.dll", "libftdi1.dll"]],
    "tools/official-debugprobe-20261022/xpack-openocd-0.12.0-7/openocd/scripts/target/swj-dp.tcl",
]


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def utc():
    return datetime.now(timezone.utc).isoformat()


def validate_preparation(plan=PLAN, artifacts=ARTIFACTS):
    manifest = verify_bundle(artifacts)
    prepared = json.loads(Path(plan).read_text(encoding="utf-8"))
    if prepared["mode"] != "fixed-random-diagnostic-cycle" or set(prepared["files"]) != set(PINNED_FILES):
        raise ValueError("Unexpected prepared execution file set")
    for relative in PINNED_FILES:
        if sha(BASE / relative) != prepared["files"][relative]:
            raise ValueError("Prepared source/tool changed: " + relative)
    if prepared["artifact_manifest_sha256"] != sha(Path(artifacts) / "artifact-manifest.json"):
        raise ValueError("Prepared artifact manifest changed")
    return prepared, manifest


def tcl_path(path):
    value = Path(path).resolve().as_posix()
    if any(char in value for char in "{}\\\r\n"):
        raise ValueError("Path cannot be represented safely in the fixed Tcl command")
    return "{" + value + "}"


def command(run, mode):
    if mode not in {"cycle", "restore"}:
        raise ValueError("Unexpected operation")
    return [str(EXE), "-s", str(TOOL / "openocd/scripts"), "-s", str(BASE),
            "-f", str(CFG), "-f", str(SCRIPT), "-c",
            f"init; mower_first_write {tcl_path(ARTIFACTS)} {tcl_path(run)} {mode}; shutdown"]


def probe_inventory():
    # Read-only Windows USB inventory. No OpenOCD init or target access here.
    query = r"""$ErrorActionPreference='Stop'
$devices=@(Get-PnpDevice -PresentOnly | Where-Object { $_.InstanceId -like '*VID_2E8A&PID_000C*' })
$result=@($devices | ForEach-Object {
    $service=(Get-PnpDeviceProperty -InstanceId $_.InstanceId -KeyName DEVPKEY_Device_Service -ErrorAction SilentlyContinue).Data
    $parent=(Get-PnpDeviceProperty -InstanceId $_.InstanceId -KeyName DEVPKEY_Device_Parent -ErrorAction SilentlyContinue).Data
    [pscustomobject]@{id=$_.InstanceId;status=$_.Status;service=$service;parent=$parent;name=$_.FriendlyName}
})
ConvertTo-Json -InputObject $result -Depth 3 -Compress"""
    completed = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", query],
                               capture_output=True, text=True, check=True, timeout=30)
    inventory = json.loads(completed.stdout)
    validate_inventory(inventory)
    return inventory


def validate_inventory(inventory):
    roots = {item["id"].upper() for item in inventory
             if item["id"].upper() == r"USB\VID_2E8A&PID_000C\E664B012CF6C1E37" and item["status"] == "OK"}
    if not roots:
        raise ValueError("The recorded Pico serial is not connected and healthy")
    # Official v2.3.1 USB descriptors put CMSIS-DAP bulk on interface zero.
    if not any("MI_00" in item["id"].upper() and str(item["service"]).lower() == "winusb"
               and str(item["parent"]).upper() in roots
               and item["status"] == "OK" for item in inventory):
        raise ValueError("Pico CMSIS-DAP WinUSB interface is not ready")


def verify_result(run, mode, log):
    """Independently hash every required complete/sector readback after native exit."""
    run = Path(run)
    lines = log.splitlines()
    for marker in ["ORIGINAL_RESTORED_BYTE_FOR_BYTE", "FIRST_WRITE_DEBUG_SETTINGS_RESTORED",
                   "FIRST_WRITE_TEST_COMPLETE"]:
        if lines.count(marker) != 1:
            raise ValueError("Missing or repeated completion marker: " + marker)
    if "RESTORE_REQUIRED_KEEP_POWER_AND_PICO_CONNECTED" in log:
        raise ValueError("Native controller requires restoration")
    phases = ["candidate", "original"] if mode == "cycle" else ["original"]
    checked = {}
    expected_sequence = []
    for phase in phases:
        expected = CANDIDATE_SHA if phase == "candidate" else ORIGINAL_SHA
        for suffix in ["before-boot", "after-boot"]:
            name = f"{phase}-{suffix}.bin"
            path = run / name
            if path.stat().st_size != SIZE or sha(path) != expected:
                raise ValueError("Full readback mismatch: " + name)
            checked[name] = sha(path)
        before_path = run / f"{phase}-before.bin"
        before = before_path.read_bytes()
        if len(before) != SIZE:
            raise ValueError("Preimage length mismatch")
        if mode == "cycle" and sha(before_path) != (ORIGINAL_SHA if phase == "candidate" else CANDIDATE_SHA):
            raise ValueError("Cycle preimage mismatch")
        original = (ARTIFACTS / "original-full.bin").read_bytes()
        if before[:0x40000] != original[:0x40000] or before[0x60000:0x1E0000] != original[0x60000:0x1E0000]:
            raise ValueError("Preimage changed outside the permitted sectors")
        checked[before_path.name] = sha(before_path)
        for number, (offset, size) in SECTORS.items():
            sector = ARTIFACTS / f"{phase}-sector-{number:02d}.bin"
            if before[offset:offset + size] != sector.read_bytes():
                expected_sequence.append(f"{phase} ERASE_AND_WRITE_SECTOR {number}")
                readback = run / f"{phase}-sector-{number:02d}-readback.bin"
                if readback.stat().st_size != size or sha(readback) != sha(sector):
                    raise ValueError("Sector readback mismatch")
                checked[readback.name] = sha(readback)
        for marker in [f"{phase} FULL_IMAGE_EXACT_BEFORE_BOOT", f"{phase} APPLICATION_STARTED",
                       f"{phase} POST_BOOT_IMAGE_EXACT", f"{phase} PHASE_COMPLETE"]:
            if lines.count(marker) != 1:
                raise ValueError("Missing phase evidence: " + marker)
    actual_sequence = [line for line in lines if " ERASE_AND_WRITE_SECTOR " in line]
    if actual_sequence != expected_sequence:
        raise ValueError("Unexpected sector programming sequence")
    expected_resets = [f"CONTROLLED_RESET {i + 1} {kind}"
                       for i, kind in enumerate(["init", "halt"] * len(phases))]
    if [line for line in lines if line.startswith("CONTROLLED_RESET ")] != expected_resets:
        raise ValueError("Unexpected reset sequence")
    return checked


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--owner-ready", action="store_true", help="Operator has a fresh owner power/wiring confirmation")
    parser.add_argument("--mode", choices=["cycle", "restore"], default="cycle")
    args = parser.parse_args(argv)
    prepared, manifest = validate_preparation()
    if not args.execute:
        print("OFFLINE_PREPARATION_VERIFIED; no USB access, reset, erase or programming")
        return 0
    if not args.owner_ready:
        raise ValueError("Wait for fresh owner wiring/power readiness before executing")
    inventory = probe_inventory()
    # Recheck immediately before creating the evidence directory and launching.
    validate_preparation()
    run = ROOT / ("live-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") + "-" + args.mode)
    run.mkdir()
    record = {"started_utc": utc(), "mode": args.mode, "status": "STARTING",
              "usb_inventory": inventory, "preparation": prepared,
              "original_sha256": manifest["original_sha256"], "candidate_sha256": manifest["candidate_sha256"],
              "limits": "Startup means application VTOR observed; owner screen check remains required. No mowing test."}
    result_path = run / "result.json"

    def save():
        result_path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")

    save()
    print("RUN_DIRECTORY=" + str(run), flush=True)
    log_path = run / "openocd.log"
    with log_path.open("wb") as output:
        process = subprocess.Popen(command(run, args.mode), cwd=BASE, stdout=output, stderr=subprocess.STDOUT,
                                   creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
        record.update(status="RUNNING_DO_NOT_DISCONNECT", openocd_pid=process.pid)
        save()
        print("OPENOCD_PID=" + str(process.pid), flush=True)
        # No external timeout, forced termination, retries or automatic restart during flash writes.
        code = process.wait()
    log = log_path.read_text(encoding="utf-8", errors="replace")
    record.update(finished_utc=utc(), native_exit_code=code, log_sha256=sha(log_path))
    try:
        if code:
            raise ValueError("OpenOCD stopped; inspect its preserved log before any recovery action")
        record["verified_readbacks"] = verify_result(run, args.mode, log)
        record["status"] = "ORIGINAL_RESTORED_AND_VERIFIED_OWNER_SCREEN_CHECK_PENDING"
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
