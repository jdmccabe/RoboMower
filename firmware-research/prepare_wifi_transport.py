"""Build a pinned, offline-only private-LAN update transport candidate.

No mower access, firmware installation, server change or socket operation.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "tools/firmware-analysis-deps"))
from keystone import Ks, KS_ARCH_ARM, KS_MODE_THUMB, KS_MODE_LITTLE_ENDIAN
from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB, CS_MODE_LITTLE_ENDIAN

ORIGINAL_SHA256 = "5f65b6dc6e3952d911c55f69ef4deac486330fe10622400ca70f72af3d375ea9"
ORIGINAL = ROOT / "private/first-write-test-20261023/artifacts/original-full.bin"
BASE = 0x08000000
APP = 0x20000
FOOTER = 0x1FFF00
HOOK = 0x0806FCEE
CAVE = 0x081AF180
ALLOWED_SECTORS = {7, 21, 23}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def prepare(output):
    original = ORIGINAL.read_bytes()
    if len(original) != 0x200000 or digest(original) != ORIGINAL_SHA256:
        raise ValueError("Pinned original firmware does not match")
    if original[HOOK - BASE:HOOK - BASE + 4] != bytes.fromhex("0120f2bd"):
        raise ValueError("Unexpected TLS getter epilogue")
    fmt, length, checksum, footer_sum = struct.unpack_from("<IIII", original, FOOTER)
    if (fmt, length) != (1, 0x18F17E) or sum(original[APP:APP + length]) != checksum:
        raise ValueError("Original application footer differs")
    if sum(original[FOOTER:FOOTER + 12]) != footer_sum:
        raise ValueError("Original footer checksum differs")
    assembly_path = ROOT / "440iq_private_lan_tls.S"
    assembly = assembly_path.read_text()
    # Keystone accepts assembly comments introduced by // in this source.
    source = "\n".join(line for line in assembly.splitlines() if not line.lstrip().startswith("//"))
    assembler = Ks(KS_ARCH_ARM, KS_MODE_THUMB | KS_MODE_LITTLE_ENDIAN)
    encoded, _ = assembler.asm(source, addr=CAVE)
    stub = bytes(encoded)
    branch, _ = assembler.asm(f"b.w 0x{CAVE:08x}", addr=HOOK)
    if len(branch) != 4 or not stub or len(stub) > 512:
        raise ValueError("Unexpected branch or stub size")
    end = CAVE - BASE + len(stub)
    if original[APP + length:end] != b"\xff" * (end - APP - length):
        raise ValueError("Proposed code cave is not unused erased space")
    candidate = bytearray(original)
    candidate[HOOK - BASE:HOOK - BASE + 4] = bytes(branch)
    candidate[CAVE - BASE:end] = stub
    new_length = end - APP
    struct.pack_into("<III", candidate, FOOTER, 1, new_length, sum(candidate[APP:end]))
    struct.pack_into("<I", candidate, FOOTER + 12, sum(candidate[FOOTER:FOOTER + 12]))
    changed = [n for n, (a, b) in enumerate(zip(original, candidate)) if a != b]
    allowed = set(range(HOOK - BASE, HOOK - BASE + 4)) | set(range(CAVE - BASE, end)) | set(range(FOOTER + 4, FOOTER + 16))
    if not set(changed) <= allowed:
        raise ValueError("Unexpected changed byte outside hook, cave or footer")
    sectors = []
    offset = 0
    for number, kib in enumerate(([16] * 4 + [64] + [128] * 7) * 2):
        size = kib * 1024
        if original[offset:offset + size] != candidate[offset:offset + size]:
            sectors.append({"number": number, "address": BASE + offset, "bytes": size})
        offset += size
    if {s["number"] for s in sectors} != ALLOWED_SECTORS:
        raise ValueError("Unexpected affected flash sectors")
    output.mkdir(parents=True, exist_ok=False)
    (output / "original-full.bin").write_bytes(original)
    (output / "candidate-full.bin").write_bytes(candidate)
    (output / "stub.bin").write_bytes(stub)
    decoder = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_LITTLE_ENDIAN)
    disassembly = [f"{i.address:08X} {i.bytes.hex()} {i.mnemonic} {i.op_str}" for i in decoder.disasm(stub, CAVE)]
    (output / "stub-disassembly.txt").write_text("\n".join(disassembly) + "\n")
    for sector in sectors:
        off, count, n = sector["address"] - BASE, sector["bytes"], sector["number"]
        for name, data in (("original", original), ("candidate", candidate)):
            fragment = bytes(data[off:off + count])
            filename = f"{name}-sector-{n:02d}.bin"
            (output / filename).write_bytes(fragment)
            sector[name + "_sha256"] = digest(fragment)
    manifest = {
        "status": "OFFLINE_CANDIDATE_ONLY_NO_MOWER_WRITE",
        "original_sha256": ORIGINAL_SHA256,
        "candidate_sha256": digest(candidate),
        "source_sha256": digest(assembly.encode()),
        "builder_sha256": digest(Path(__file__).read_bytes()),
        "hook": HOOK, "cave": CAVE, "stub_bytes": len(stub),
        "original_app_bytes": length, "candidate_app_bytes": new_length,
        "changed_bytes": len(changed), "sectors": sectors,
        "purpose": "Preserve native TLS policy except backend1 with a canonical RFC1918 IPv4 host. No updater, install trigger, motion command or trust-key change is added.",
        "limits": "CPU emulation and hardware validation are separate gates. This is not a working Wi-Fi updater or a vendor update package.",
    }
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(prepare(args.output), indent=2))
