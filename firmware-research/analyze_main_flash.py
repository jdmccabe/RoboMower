"""Offline inventory of two matching 2 MiB STM32F469 flash readbacks.

No hardware or network access. Outputs stay beside the private input files.
This inventories bytes and plausible vectors; it does not certify a restore.
"""

import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import re
import struct

BASE = 0x08000000
SIZE = 0x200000


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def in_ram(value):
    return (0x10000000 < value <= 0x10010000 or
            0x20000000 < value <= 0x20060000)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("first", type=Path)
    parser.add_argument("second", type=Path)
    args = parser.parse_args()
    first = args.first.read_bytes()
    second = args.second.read_bytes()
    if len(first) != SIZE or len(second) != SIZE:
        raise SystemExit("Both inputs must be exactly 2 MiB")
    if first != second:
        mismatch = next(i for i, (a, b) in enumerate(zip(first, second)) if a != b)
        raise SystemExit(f"Readbacks differ at 0x{BASE + mismatch:08X}")

    vectors = []
    for offset in range(0, SIZE - 64, 0x200):
        words = struct.unpack_from("<16I", first, offset)
        if (in_ram(words[0]) and words[0] % 4 == 0 and
                words[1] & 1 and BASE <= words[1] < BASE + SIZE and
                sum(w == 0 or (w & 1 and BASE <= w < BASE + SIZE)
                    for w in words[1:]) >= 13):
            vectors.append({"address": f"0x{BASE + offset:08X}",
                            "words": [f"0x{w:08X}" for w in words]})

    strings = [{"address": f"0x{BASE + m.start():08X}",
                "value": m.group().decode("ascii")}
               for m in re.finditer(rb"[ -~]{6,}\x00", first)
               if len(m.group()) < 1024]
    for item in strings:
        item["value"] = item["value"].rstrip("\x00")
    identities = [s for s in strings if re.search(
        r"\b(?:\d+\.\d+_(?:Main|[A-Za-z]+)-(?:App|Boot)[A-Za-z0-9_.-]*|"
        r"5470181[0-9A-Za-z_.-]*|FreeRTOS|ThreadX)\b", s["value"])]

    # STM32F469 2 MiB dual-bank geometry; not a flash-driver probe.
    sectors = []
    offset = 0
    for number, size_kib in enumerate(([16] * 4 + [64] + [128] * 7) * 2):
        size = size_kib * 1024
        block = first[offset:offset + size]
        counts = Counter(block)
        entropy = -sum((c / size) * math.log2(c / size) for c in counts.values())
        sectors.append({"number": number, "address": f"0x{BASE + offset:08X}",
                        "bytes": size, "sha256": sha256(block),
                        "ff_bytes": counts[255], "zero_bytes": counts[0],
                        "entropy_bits_per_byte": round(entropy, 4)})
        offset += size
    assert offset == SIZE

    previous_partials = []
    for name in ["main-internal-pass1.bin.partial", "main-internal-a3-pass1.bin.partial"]:
        path = args.first.parent / name
        if path.exists():
            partial = path.read_bytes()
            previous_partials.append({"file": name, "bytes": len(partial),
                                      "sha256": sha256(partial),
                                      "matches_full_prefix": first[:len(partial)] == partial})

    result = {"status": "Two complete readbacks match byte for byte",
              "base": f"0x{BASE:08X}", "bytes": SIZE, "sha256": sha256(first),
              "files": [str(args.first.resolve()), str(args.second.resolve())],
              "previous_partials": previous_partials,
              "vector_candidates": vectors, "identity_strings": identities,
              "sectors": sectors,
              "limits": ["Raw internal flash only, not a signed update package",
                         "External storage and other boards are not included",
                         "Plausible vectors are static evidence, not proof of runtime use",
                         "No programming or restore has been tested"]}
    out = args.first.parent / "main-internal-analysis.json"
    if out.exists():
        raise SystemExit("Analysis evidence already exists; preserve it")
    out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    strings_out = args.first.parent / "main-internal-strings.private.json"
    if strings_out.exists():
        raise SystemExit("String evidence already exists; preserve it")
    strings_out.write_text(json.dumps(strings, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: result[k] for k in ["status", "bytes", "sha256",
                                          "previous_partials", "vector_candidates"]}, indent=2))
    print("Private offline inventory:", out)


if __name__ == "__main__":
    main()
