"""Carve the verified public updater without executing its installer.

Specific to Robotic Mower Upgrade 2.1.3, downloaded 2026-09-12.
The embedded MSI and CAB each have their first 512 bytes XORed with FF.
This is installer-container obfuscation, not mower firmware decryption.
Use 7-Zip to unpack the resulting CAB. Never execute extracted update scripts.
"""
import argparse
import hashlib
import json
import struct
from pathlib import Path

EXPECTED_SHA256 = "c2b27593e01fd832ea7d375d3320748d1866bbf3cd8713be621bbedc7264690c"


def carve(source: Path, output: Path):
    data = source.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if digest != EXPECTED_SHA256:
        raise ValueError("Unrecognized updater SHA-256; inspect its format separately")
    inverted = lambda value: bytes(b ^ 255 for b in value)
    msi_start = data.find(inverted(bytes.fromhex("d0cf11e0a1b11ae1")))
    cab_start = data.find(inverted(b"MSCF"), msi_start + 512)
    if msi_start < 0 or cab_start < msi_start + 512:
        raise ValueError("Expected embedded MSI/CAB not found")
    header = inverted(data[cab_start:cab_start + 512])
    cab_size = struct.unpack_from("<I", header, 8)[0]
    if cab_size < 512 or cab_start + cab_size > len(data):
        raise ValueError("CAB length is outside the source file")
    output.mkdir(parents=True, exist_ok=True)
    parts = {
        "updater.msi": inverted(data[msi_start:msi_start + 512]) + data[msi_start + 512:cab_start],
        "payload.cab": header + data[cab_start + 512:cab_start + cab_size],
    }
    if any((output / name).exists() for name in [*parts, "manifest.json"]):
        raise FileExistsError("Use a new output directory")
    manifest = {"source_sha256": digest, "msi_offset": msi_start,
                "cab_offset": cab_start, "files": {}}
    for name, value in parts.items():
        (output / name).write_bytes(value)
        manifest["files"][name] = {"size": len(value), "sha256": hashlib.sha256(value).hexdigest()}
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(json.dumps(carve(args.source, args.output), indent=2))
