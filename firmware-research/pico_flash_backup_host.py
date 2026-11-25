"""Guarded host capture for two internal-flash reads; owner checks required."""
import argparse
import base64
import datetime
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from serial.tools import list_ports
from mpremote.transport_serial import SerialTransport
from pico_raw_stream import stdout_lines


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--owner-motor-isolation-confirmed", action="store_true", required=True)
    parser.add_argument("--attempt", type=int, choices=(1, 2, 3), default=1)
    args = parser.parse_args()
    source = Path(__file__).resolve().parent
    evidence = source / "private/pico-setup-20261022"
    prior = json.loads((evidence / "read-probe-attempt-02.json").read_text())
    assert prior["result"]["status"] == "RDP0_SAMPLE_READ"
    assert hashlib.sha256((source / "pico_swd_read_probe.py").read_bytes()).hexdigest() == prior["reader_sha256"]
    ports = [p for p in list_ports.comports() if p.vid == 0x2E8A and p.pid == 5 and p.serial_number == "E664B012CF6C1E37"]
    assert len(ports) == 1, "Expected Pico not uniquely present"
    port = ports[0].device
    command = [sys.executable, "-u", "-m", "mpremote", "connect", port, "resume"]
    record_path = evidence / ("flash-backup-attempt-%02d.json" % args.attempt)
    prefix = "main-internal-a%d-pass" % args.attempt
    record = {
        "client_date": "2026-10-22",
        "started_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "status": "Preparing; no automatic retry",
        "port": port,
        "pico_serial": ports[0].serial_number,
        "owner_checks": "Harness resistance/insulation and all four motor disconnections confirmed; mower awake and stopped",
        "range": {"start": "0x08000000", "bytes": 2097152},
        "host_tests": "16 bulk-reader/stream/recovery tests passed; underlying read probe passed 16 tests",
        "copies": {},
        "mower_memory_writes": False,
        "changes": "20us half-cycle; batched USB serial capture; bounded ADIv5 RESEND recovery with two matching parity-valid copies at 100us timing",
    }
    with record_path.open("x", encoding="utf-8") as f:
        json.dump(record, f, indent=2)
    process = None
    transport = None
    current_file = None
    start = time.monotonic()
    try:
        hashes = {}
        for name in ("pico_swd_read_probe.py", "pico_swd_flash_read.py"):
            hashes[name] = hashlib.sha256((source / name).read_bytes()).hexdigest()
            subprocess.run(command + ["fs", "cp", str(source / name), ":" + name], check=True, timeout=30)
        code = """import machine,hashlib,sys
assert machine.unique_id().hex()=='e664b012cf6c1e37'
"""
        for name, digest in hashes.items():
            code += "with open(%r,'rb') as f:\n    assert hashlib.sha256(f.read()).digest().hex()==%r\n" % (name, digest)
        code += """from machine import Pin
from time import sleep_us
sys.modules.pop('pico_swd_flash_read',None)
from pico_swd_flash_read import FlashReader,backup_two
try:
    before={n:Pin(n,Pin.IN,pull=None).value() for n in (0,1,4,5,6)}
    print('INPUT_BEFORE_BACKUP',before)
    if before[1]!=1 or before[5]!=0:
        raise RuntimeError('Mower-side input preflight failed; no backup started')
    backup_two(FlashReader(Pin,sleep_us))
finally:
    for n in (0,1,4,5,6):
        Pin(n,Pin.IN,pull=None)
    print('ALL_TEST_PINS_INPUT')
"""
        (evidence / ("flash-backup-remote-%02d.py" % args.attempt)).write_text(code, encoding="utf-8")
        record["source_hashes"] = hashes
        record["status"] = "Reading"
        transport = SerialTransport(port)
        transport.enter_raw_repl(soft_reset=False)
        transport.exec_raw_no_follow(code)
        transport.serial.timeout = 0.2
        active = None
        offset = 0
        digest = None
        complete = False
        inputs = False
        with (evidence / ("flash-backup-stream-%02d.txt" % args.attempt)).open("x", encoding="utf-8") as log:
            for raw in stdout_lines(transport.serial):
                log.write(raw)
                line = raw.strip()
                if line.startswith("FLASH_PASS_BEGIN "):
                    _, pass_text, size = line.split()
                    active = int(pass_text)
                    assert active in (1, 2) and active not in record["copies"] and int(size) == 2097152
                    assert current_file is None
                    current_file = (evidence / (prefix + "%d.bin.partial" % active)).open("xb")
                    digest = hashlib.sha256()
                    offset = 0
                    print("Reading internal flash, pass %d/2" % active, flush=True)
                elif line.startswith("FLASH_CHUNK "):
                    _, pass_text, offset_text, expected, payload = line.split(" ", 4)
                    assert current_file is not None and int(pass_text) == active and int(offset_text) == offset
                    data = base64.b64decode(payload, validate=True)
                    assert len(data) == 512 and hashlib.sha256(data).hexdigest() == expected
                    assert offset + len(data) <= 2097152
                    current_file.write(data)
                    digest.update(data)
                    offset += len(data)
                    if offset % 65536 == 0:
                        print("Pass %d: %d/2048 KiB; elapsed %.1fs" % (active, offset // 1024, time.monotonic() - start), flush=True)
                elif line.startswith("FLASH_PASS_END "):
                    _, pass_text, expected = line.split()
                    assert int(pass_text) == active and offset == 2097152 and digest.hexdigest() == expected
                    current_file.flush()
                    os.fsync(current_file.fileno())
                    current_file.close()
                    current_file = None
                    partial = evidence / (prefix + "%d.bin.partial" % active)
                    final = evidence / (prefix + "%d.bin" % active)
                    assert not final.exists()
                    partial.rename(final)
                    record["copies"][str(active)] = {"file": final.name, "bytes": offset, "sha256": expected}
                    print("Pass %d complete; host and Pico SHA-256 agree: %s" % (active, expected), flush=True)
                    active = None
                elif line.startswith("BACKUP_COMPLETE"):
                    complete = True
                    print(line, flush=True)
                elif line == "ALL_TEST_PINS_INPUT":
                    inputs = True
                    print(line, flush=True)
                elif line.startswith("CALIBRATION_MATCH"):
                    record["calibration"] = line
                    print(line, flush=True)
                else:
                    print(line, flush=True)
        assert complete and inputs and len(record["copies"]) == 2
        assert record["copies"]["1"]["sha256"] == record["copies"]["2"]["sha256"], "Full copies differ; preserve both"
        for copy in record["copies"].values():
            assert hashlib.sha256((evidence / copy["file"]).read_bytes()).hexdigest() == copy["sha256"]
        record["status"] = "Two complete matching internal-flash copies verified"
        record["all_test_pins_input"] = True
        record["volatile_debug_settings_restored"] = True
        print(record["status"], flush=True)
    except BaseException as error:
        record["status"] = "Stopped or failed; preserve evidence, no automatic retry"
        record["exception"] = repr(error)
        if transport is not None:
            # Stop this task's own Pico program; its finally clauses release GPIO.
            transport.serial.write(b"\x03\x03")
            transport.serial.flush()
            time.sleep(0.2)
            record["interrupt_reply"] = transport.serial.read(max(1, transport.serial.in_waiting)).decode("utf-8", "replace")
        raise
    finally:
        if current_file is not None:
            current_file.close()
        if transport is not None:
            transport.close()
        record["elapsed_seconds"] = time.monotonic() - start
        record_path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
