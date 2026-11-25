"""Create private binary fixtures and run the real Jim Tcl test code without USB."""
from pathlib import Path
import argparse
import itertools
import subprocess

from prepare_first_write import verify_bundle

base = Path(__file__).resolve().parent
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--attempt", required=True)
args = parser.parse_args()
if not args.attempt.isalnum():
    raise SystemExit("Use an alphanumeric attempt label")
root = base / "private/first-write-test-20261023"
artifacts = root / "artifacts"
verify_bundle(artifacts)
run = root / ("offline-" + args.attempt)
if run.exists():
    raise SystemExit("Preserve the existing offline attempt")
fixtures = run / "fixtures"
fixtures.mkdir(parents=True)
original = (artifacts / "original-full.bin").read_bytes()
candidate = (artifacts / "candidate-full.bin").read_bytes()
for state6, state23 in itertools.product(["original", "candidate", "erased"], repeat=2):
    image = bytearray(original)
    for state, start in [(state6, 0x40000), (state23, 0x1E0000)]:
        data = b"\xff" * 0x20000 if state == "erased" else (original if state == "original" else candidate)[start:start + 0x20000]
        image[start:start + 0x20000] = data
    (fixtures / f"{state6}-{state23}.bin").write_bytes(image)
outside = bytearray(original); outside[0x10000] ^= 1
(fixtures / "outside-bad.bin").write_bytes(outside)
(fixtures / "short.bin").write_bytes(original[:1024])
bad_sector = bytearray(original[0x40000:0x60000]); bad_sector[0] ^= 1
(fixtures / "bad-sector.bin").write_bytes(bad_sector)
executable = base / "tools/official-debugprobe-20261022/xpack-openocd-0.12.0-7/bin/openocd.exe"
command = [str(executable), "-s", str(base), "-c", "noinit", "-c", f"set fw_test_root {{{run.as_posix()}}}", "-f", str(base / "test_440iq_first_write.tcl")]
completed = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", timeout=120)
(run / "test-log.txt").write_text(completed.stdout, encoding="utf-8")
for line in completed.stdout.splitlines():
    if "OFFLINE_WRITE_TEST" in line or "Error:" in line or "Traceback" in line:
        print(line)
if completed.returncode:
    print(completed.stdout[-2500:])
raise SystemExit(completed.returncode)
