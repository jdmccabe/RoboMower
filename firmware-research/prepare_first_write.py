"""Build and verify this mower's fixed diagnostic-text experiment. No hardware I/O."""

import argparse
import hashlib
import json
from pathlib import Path
import struct

BASE = 0x08000000
SIZE = 0x200000
ORIGINAL_SHA = "5f65b6dc6e3952d911c55f69ef4deac486330fe10622400ca70f72af3d375ea9"
CANDIDATE_SHA = "edd6c94348e5783bf8a7b6022ab92fcc4982624218b7dc252073e3fe12f89952"
PATCH_OFFSET = 0x40157
FOOTER = 0x1FFF00
APP_START = 0x20000
APP_LENGTH = 0x18F17E
SECTORS = {6: (0x40000, 0x20000), 23: (0x1E0000, 0x20000)}
DIFFS = {0x40157: (0x63, 0x43), 0x1FFF08: (0xEC, 0xCC), 0x1FFF0C: (0xD8, 0xB8)}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def check_original(original):
    if len(original) != SIZE or digest(original) != ORIGINAL_SHA:
        raise ValueError("Original image does not match the verified owner backup")


def check_checksums(image, expected_app, expected_footer):
    version, length, app_sum, footer_sum = struct.unpack_from("<4I", image, FOOTER)
    if (version, length, app_sum, footer_sum) != (1, APP_LENGTH, expected_app, expected_footer):
        raise ValueError("Unexpected footer values")
    if sum(image[APP_START:APP_START + length]) & 0xFFFFFFFF != app_sum:
        raise ValueError("Application byte sum mismatch")
    if sum(image[FOOTER:FOOTER + 12]) & 0xFFFFFFFF != footer_sum:
        raise ValueError("Footer byte sum mismatch")


def validate_pair(original, candidate):
    check_original(original)
    if len(candidate) != SIZE or digest(candidate) != CANDIDATE_SHA:
        raise ValueError("Candidate does not match the fixed diagnostic experiment")
    actual = {i: (a, b) for i, (a, b) in enumerate(zip(original, candidate)) if a != b}
    if actual != DIFFS:
        raise ValueError("Unexpected byte changes")
    check_checksums(original, 0x0A3E1CEC, 0x2D8)
    check_checksums(candidate, 0x0A3E1CCC, 0x2B8)


def build_candidate(original):
    check_original(original)
    if original[0x40150:0x40159] != b"Random.c\0":
        raise ValueError("Diagnostic string is not at its reviewed location")
    candidate = bytearray(original)
    candidate[PATCH_OFFSET] = ord("C")
    app_sum = sum(candidate[APP_START:APP_START + APP_LENGTH]) & 0xFFFFFFFF
    struct.pack_into("<I", candidate, FOOTER + 8, app_sum)
    struct.pack_into("<I", candidate, FOOTER + 12, sum(candidate[FOOTER:FOOTER + 12]))
    result = bytes(candidate)
    validate_pair(original, result)
    return result


def expected_files(original, candidate):
    result = {"original-full.bin": original, "candidate-full.bin": candidate}
    for number, (offset, size) in SECTORS.items():
        result[f"original-sector-{number:02d}.bin"] = original[offset:offset + size]
        result[f"candidate-sector-{number:02d}.bin"] = candidate[offset:offset + size]
    return result


def prepare(source, destination):
    original = Path(source).read_bytes()
    candidate = build_candidate(original)
    destination = Path(destination)
    if destination.exists():
        raise FileExistsError("Preserve the existing artifact directory")
    payloads = expected_files(original, candidate)
    manifest = {
        "status": "Offline candidate and original sector backups prepared; no live writes",
        "target": "Owner Automower 440 iQ STM32F469NIH6",
        "source": str(Path(source).resolve()),
        "original_sha256": ORIGINAL_SHA, "candidate_sha256": CANDIDATE_SHA,
        "diagnostic_change": "Random.c -> Random.C",
        "application_length": APP_LENGTH,
        "diffs": [{"address": f"0x{BASE + offset:08X}", "before": before, "after": after}
                  for offset, (before, after) in DIFFS.items()],
        "sectors": [{"number": number, "offset": offset, "bytes": size}
                    for number, (offset, size) in SECTORS.items()],
        "files": {name: {"bytes": len(data), "sha256": digest(data)}
                  for name, data in payloads.items()},
        "limits": ["Static reference review cannot exclude every computed string reference",
                   "No erase/program/restore cycle tested yet",
                   "Bootloader, executable instructions, OTP, external storage and other boards unchanged"]}
    destination.mkdir(parents=True)
    for name, data in payloads.items():
        (destination / name).write_bytes(data)
    (destination / "artifact-manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    verify_bundle(destination)
    return manifest


def verify_bundle(directory):
    directory = Path(directory)
    original = (directory / "original-full.bin").read_bytes()
    candidate = (directory / "candidate-full.bin").read_bytes()
    validate_pair(original, candidate)
    manifest = json.loads((directory / "artifact-manifest.json").read_text())
    expected = expected_files(original, candidate)
    if set(manifest["files"]) != set(expected):
        raise ValueError("Unexpected manifest file set")
    for name, data in expected.items():
        actual = (directory / name).read_bytes()
        if actual != data or manifest["files"][name] != {"bytes": len(data), "sha256": digest(data)}:
            raise ValueError("Sector/artifact integrity mismatch: " + name)
    if manifest["original_sha256"] != ORIGINAL_SHA or manifest["candidate_sha256"] != CANDIDATE_SHA:
        raise ValueError("Unexpected manifest image hashes")
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    result = prepare(args.source, args.destination)
    print(json.dumps({key: result[key] for key in ["status", "original_sha256", "candidate_sha256", "diffs", "sectors"]}, indent=2))
