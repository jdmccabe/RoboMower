"""Offline inert RAM-installer payload: marker, bounded wait, normal-app reset.

No flash, filesystem, radio, motor or vendor-driver calls. The native loader
must verify/copy the complete payload before it enters this code.
"""
import hashlib
import json
from pathlib import Path
import secrets
import struct

from prepare_owner_installer import Ks, KS_ARCH_ARM, KS_MODE_THUMB, KS_MODE_LITTLE_ENDIAN
from owner_update_key import private_path

RAM, STACK, PARK, EXIT = 0x20000000, 0x2004F000, 0x20000040, 0x20000060
MARKER, RELEASE, VALUE = 0x20000100, 0x20000104, 0x434F4458
SIZE = 0x21000

ENTRY_ASM = '''
    cpsid i
    ldr r0, =0x20000100
    ldr r1, =0x434f4458
    str r1, [r0]
    movs r1, #0
    str r1, [r0, #4]
    ldr r2, =0x20000000
    movw r1, #0xb6b6
    strh r1, [r2]
    mov.w r3, #0x40000000
    b.w 0x20000040
    .align 2
    .ltorg
'''
PARK_ASM = '''
    ldr r1, [r0, #4]
    cmp r1, #1
    beq 0x20000060
    subs r3, #1
    bne 0x20000040
    b.w 0x20000060
'''
EXIT_ASM = '''
    ldr r0, =0xe000ed0c
    ldr r1, =0x05fa0004
    ldr r2, [r0]
    and r2, r2, #0x700
    orr r1, r1, r2
    dsb
    str r1, [r0]
    dsb
reset_wait:
    b reset_wait
    .align 2
    .ltorg
'''


def build():
    payload = bytearray((i * 37 + 11) % 256 for i in range(SIZE))
    struct.pack_into('<2I', payload, 0, STACK, RAM + 9)
    assembler = Ks(KS_ARCH_ARM, KS_MODE_THUMB | KS_MODE_LITTLE_ENDIAN)
    sections = []
    for address, source, limit in ((RAM + 8, ENTRY_ASM, PARK - RAM - 8),
                                   (PARK, PARK_ASM, EXIT - PARK),
                                   (EXIT, EXIT_ASM, MARKER - EXIT)):
        encoded, _ = assembler.asm(source, addr=address)
        if encoded is None or not 0 < len(encoded) <= limit:
            raise ValueError('Inert code section exceeds its fixed range')
        payload[address - RAM:address - RAM + len(encoded)] = bytes(encoded)
        sections.append((address, len(encoded)))
    # Entry overwrites these words, making actual entry distinguishable from a copy.
    struct.pack_into('<2I', payload, MARKER - RAM, 0, 0)
    return bytes(payload), {'status': 'OFFLINE_INERT_RAM_PAYLOAD_ONLY', 'bytes': SIZE,
        'sha256': hashlib.sha256(payload).hexdigest(), 'sections': sections,
        'stack': STACK, 'entry': RAM + 9, 'park': PARK, 'exit': EXIT,
        'marker_address': MARKER, 'marker_value': VALUE, 'release_address': RELEASE,
        'release_value': 1, 'wait_iterations_maximum': 0x40000000,
        'clock_limit': 'Finite instruction count, not a qualified wall-clock duration.',
        'scope': 'Before waiting, writes native app-boot flagB6B6. Host release or counter expiry requests normal system reset. No flash/filesystem/radio/motor calls or writes.',
        'limits': 'Physical watchdog behavior, staged-file activation and reset recovery remain separate live gates.'}


def prepare(output):
    output = private_path(output)
    payload, manifest = build()
    output.mkdir(parents=True, exist_ok=False)
    name = 'cxu-' + secrets.token_hex(8) + '.bin'
    (output / name).write_bytes(payload)
    manifest['payload_filename'] = name
    (output / 'manifest.json').write_text(json.dumps(manifest, indent=2))
    return manifest


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(prepare(args.output), indent=2))
