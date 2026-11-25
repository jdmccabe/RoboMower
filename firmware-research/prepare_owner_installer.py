"""Offline prototype: owner-key routing, preserving ordinary vendor verification.

No private key, installer payload or mower access is provided. The optional
CLI saves an offline candidate; it does not install it.
"""
import hashlib
from pathlib import Path
import struct
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'tools/firmware-analysis-deps'))
from keystone import Ks, KS_ARCH_ARM, KS_MODE_THUMB, KS_MODE_LITTLE_ENDIAN

BASE_SHA = 'b59831067d05cc2800c91de6bcbf139263193d41b6fef765bebb4b69de55b8ab'
BASE_IMAGE = ROOT / 'private/wireless-update-20261024/transport-artifacts-v2/candidate-full.bin'
FLASH = 0x08000000
FILENAME = 0x081AF240
EXISTS = 0x081AF340
COMPONENT = 0x081AF380
READ_GUARD = 0x081AF440
MODULUS = 0x081AF480
EXPONENT = 0x081AF580
END = 0x081AF584
FOOTER = 0x1FFF00

FILENAME_ASM = '''
    push {r0-r4, lr}
    cmp r0, #0
    beq filename_original
    mov r3, r0
    ldrb r4, [r3], #1
    cmp r4, #0x63
    bne filename_original
    ldrb r4, [r3], #1
    cmp r4, #0x78
    bne filename_original
    ldrb r4, [r3], #1
    cmp r4, #0x75
    bne filename_original
    ldrb r4, [r3], #1
    cmp r4, #0x2d
    bne filename_original
    movs r2, #16
filename_hex:
    ldrb r4, [r3], #1
    cmp r4, #0x30
    blo filename_original
    cmp r4, #0x39
    bls filename_hex_ok
    cmp r4, #0x61
    blo filename_original
    cmp r4, #0x66
    bhi filename_original
filename_hex_ok:
    subs r2, #1
    bne filename_hex
    ldrb r4, [r3], #1
    cmp r4, #0x2e
    bne filename_original
    ldrb r4, [r3], #1
    cmp r4, #0x62
    bne filename_original
    ldrb r4, [r3], #1
    cmp r4, #0x69
    bne filename_original
    ldrb r4, [r3], #1
    cmp r4, #0x6e
    bne filename_original
    ldrb r4, [r3]
    cmp r4, #0
    bne filename_original
    movs r4, #0xf0
    str r4, [sp, #8]
filename_original:
    pop {r0-r4, lr}
    b.w 0x08059624
'''

EXISTS_ASM = '''
    cmp r0, #0xf0
    beq exists_owner
    b.w 0x08045784
exists_owner:
    cmp r1, #0
    beq exists_fail
    movs r0, #1
    strb r0, [r1]
    bx lr
exists_fail:
    movs r0, #0
    bx lr
'''

COMPONENT_ASM = '''
    cmp r0, #0xf0
    beq component_owner
    b.w 0x08045878
component_owner:
    push {r4, lr}
    cmp r1, #0
    beq component_modulus
    cmp r1, #2
    bne component_fail
    movs r4, #3
    ldr r1, =0x081AF580
    b component_copy
component_modulus:
    movw r4, #256
    ldr r1, =0x081AF480
component_copy:
    cmp r3, #0
    beq component_fail
    cmp r2, r4
    blo component_fail
    ldr r12, [sp, #8]
    cmp r12, #0
    beq component_fail
    str r4, [r3]
component_loop:
    ldrb r0, [r1], #1
    strb r0, [r12], #1
    subs r4, #1
    bne component_loop
    movs r0, #1
    pop {r4, pc}
component_fail:
    movs r0, #0
    pop {r4, pc}
    .align 2
    .ltorg
'''

READ_GUARD_ASM = '''
    push {r4, lr}
    bl 0x08063fc6
    cmp r0, #0
    bne read_guard_return
    cmp r8, #0xf0
    bne read_guard_return
    mov.w r8, #-1
read_guard_return:
    pop {r4, pc}
'''


def build(base, modulus):
    if len(base) != 0x200000 or hashlib.sha256(base).hexdigest() != BASE_SHA:
        raise ValueError('Exact accepted transport image required')
    if len(modulus) != 256 or not modulus[0] & 0x80 or not modulus[-1] & 1:
        raise ValueError('2048-bit odd owner public modulus required')
    fmt, old_length, checksum, footer_sum = struct.unpack_from('<4I', base, FOOTER)
    if fmt != 1 or sum(base[0x20000:0x20000 + old_length]) != checksum or sum(base[FOOTER:FOOTER + 12]) != footer_sum:
        raise ValueError('Base footer mismatch')
    if base[0x20000 + old_length:END - FLASH] != b'\xff' * (END - FLASH - 0x20000 - old_length):
        raise ValueError('Owner routing space is not erased padding')
    assembler = Ks(KS_ARCH_ARM, KS_MODE_THUMB | KS_MODE_LITTLE_ENDIAN)
    candidate, sections = bytearray(base), []
    def place(address, data):
        candidate[address - FLASH:address - FLASH + len(data)] = data
        sections.append((address, len(data)))
    for address, source, limit in ((FILENAME, FILENAME_ASM, EXISTS - FILENAME),
                                   (EXISTS, EXISTS_ASM, COMPONENT - EXISTS),
                                   (COMPONENT, COMPONENT_ASM, READ_GUARD - COMPONENT),
                                   (READ_GUARD, READ_GUARD_ASM, MODULUS - READ_GUARD)):
        encoded, _ = assembler.asm(source, addr=address)
        if encoded is None:
            raise ValueError(f'Assembler could not encode routing section at{address:08X}')
        data = bytes(encoded)
        if not data or len(data) > limit:
            raise ValueError('Routing section exceeds reserved range')
        place(address, data)
    place(MODULUS, modulus)
    place(EXPONENT, b'\x01\0\x01')
    hooks = ((0x0805E724, 0x08059624, FILENAME),
             (0x08037B42, 0x08045784, EXISTS),
             (0x08037B54, 0x08045878, COMPONENT),
             (0x08037B6C, 0x08045878, COMPONENT),
             (0x080596B8, 0x08063FC6, READ_GUARD),
             (0x08059754, 0x08063FC6, READ_GUARD))
    for address, original, target in hooks:
        before, _ = assembler.asm(f'bl 0x{original:x}', addr=address)
        after, _ = assembler.asm(f'bl 0x{target:x}', addr=address)
        if len(after) != 4 or base[address - FLASH:address - FLASH + 4] != bytes(before):
            raise ValueError('Native verifier call site differs')
        place(address, bytes(after))
    struct.pack_into('<3I', candidate, FOOTER, 1, END - FLASH - 0x20000,
                     sum(candidate[0x20000:END - FLASH]))
    struct.pack_into('<I', candidate, FOOTER + 12, sum(candidate[FOOTER:FOOTER + 12]))
    allowed = set(range(FOOTER + 4, FOOTER + 16))
    for address, size in sections:
        allowed.update(range(address - FLASH, address - FLASH + size))
    changed = {i for i, (a, b) in enumerate(zip(base, candidate)) if a != b}
    if not changed <= allowed:
        raise ValueError('Changed bytes outside routing, public key or footer')
    sectors, offset = set(), 0
    for number, kib in enumerate(([16] * 4 + [64] + [128] * 7) * 2):
        size = kib * 1024
        if candidate[offset:offset + size] != base[offset:offset + size]:
            sectors.add(number)
        offset += size
    if sectors != {5, 6, 21, 23}:
        raise ValueError('Unexpected owner routing sector scope')
    return bytes(candidate), {'status': 'OFFLINE_PROTOTYPE_ONLY', 'sectors': sorted(sectors),
        'sections': sections, 'changed_bytes': len(changed),
        'candidate_sha256': hashlib.sha256(candidate).hexdigest(),
        'owner_public_modulus_sha256': hashlib.sha256(modulus).hexdigest(),
        'scope': 'Only exact cxu-16lowerhex.bin names in Firmware.ExtractInstallerFile select owner public key0xF0. Read errors invalidate that verification key within the native verifier; its epilogue restores the caller register. Vendor lookup and signing/advanced login are unchanged.'}


def prepare(output, public_key_path):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from owner_update_key import private_path
    output, public_key_path = private_path(output), private_path(public_key_path)
    public_der = public_key_path.read_bytes()
    public = serialization.load_der_public_key(public_der)
    if not isinstance(public, rsa.RSAPublicKey) or public.key_size != 2048 or public.public_numbers().e != 65537:
        raise ValueError('RSA2048 public key with exponent65537 required')
    base = BASE_IMAGE.read_bytes()
    candidate, metadata = build(base, public.public_numbers().n.to_bytes(256, 'big'))
    output.mkdir(parents=True, exist_ok=False)
    (output / 'original-full.bin').write_bytes(base)
    (output / 'candidate-full.bin').write_bytes(candidate)
    (output / 'owner-public-key.der').write_bytes(public_der)
    sectors = []
    for number, offset in ((5, 0x20000), (6, 0x40000), (21, 0x1A0000), (23, 0x1E0000)):
        item = {'number': number, 'address': FLASH + offset, 'bytes': 0x20000}
        for phase, data in (('original', base), ('candidate', candidate)):
            fragment = data[offset:offset + 0x20000]
            (output / f'{phase}-sector-{number:02d}.bin').write_bytes(fragment)
            item[phase + '_sha256'] = hashlib.sha256(fragment).hexdigest()
        sectors.append(item)
    metadata.update(status='OFFLINE_OWNER_AUTH_CANDIDATE_NOT_INSTALLED',
        original_sha256=BASE_SHA, sectors=sectors,
        owner_public_der_sha256=hashlib.sha256(public_der).hexdigest(),
        builder_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        baseline_meaning='original artifacts refer to the currently accepted transport firmware, not the factory image',
        limits='Four-sector host/controller and live signature/staging/startup gates remain required. No flash worker is included.')
    (output / 'manifest.json').write_text(__import__('json').dumps(metadata, indent=2))
    return metadata


if __name__ == '__main__':
    import argparse
    import json
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--public-key', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(prepare(args.output, args.public_key), indent=2))
