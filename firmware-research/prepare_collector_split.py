"""Permit the stock active flush for one exact, stationary recording profile."""
import struct

import prepare_collector_recording as recording


FLUSH = (5412, 10)
FLUSH_ENTRY, NATIVE_FLUSH = 0x0802614C, 0x08198BA2
SHAPE_CALLS = (0x081F000E, 0x081F00D6)
TAIL_BRANCH = 0x081F018A
SHAPE, TAIL, END = 0x081F0700, 0x081F0760, 0x081F07C0


def build(recording_image):
    original = recording.original
    image = bytearray(recording_image)
    asm = original.Ks(original.KS_ARCH_ARM, original.KS_MODE_THUMB | original.KS_MODE_LITTLE_ENDIAN)
    dis = original.Cs(original.CS_ARCH_ARM, original.CS_MODE_THUMB)
    require = recording.require

    def replace(address, expected, payload):
        offset = address - original.FLASH
        require(len(payload) == len(expected) and image[offset:offset + len(expected)] == expected,
                'Split recording hook or empty annex anchor differs')
        image[offset:offset + len(payload)] = payload

    def assemble(address, source):
        return bytes(asm.asm(source, addr=address)[0])

    def annex(address, limit, source, targets):
        raw = assemble(address, source)
        calls = [int(ins.op_str[1:], 16) for ins in dis.disasm(raw, address) if ins.mnemonic == 'b.w']
        require(tuple(calls) == targets and address + len(raw) <= limit, 'Split recording annex extent differs')
        replace(address, b'\xff' * len(raw), raw)

    def branch(address, mnemonic, target):
        payload = assemble(address, f'{mnemonic} {target:#x}')
        checked, = dis.disasm(payload, address)
        require(len(payload) == 4 and checked.mnemonic == mnemonic and int(checked.op_str[1:], 16) == target,
                'Split recording branch relocation differs')
        return payload

    # A distinct shape result follows the same runtime and stationary gates as
    # Start. Start and Stop keep their existing shape, gates and native entries.
    annex(SHAPE, TAIL, f'''
        ldrh r1, [r0, #4]
        movw r2, #{FLUSH[0]}
        cmp r1, r2
        beq flush
        b.w {recording.SHAPE}
    flush:
        ldrh r1, [r0, #6]
        cmp r1, #{FLUSH[1]}
        bne deny
        ldrh r2, [r0, #10]
        cmp r2, #4
        bne deny
        ldr r2, [r0, #12]
        cbz r2, deny
        ldr r2, [r2]
        cmp r2, #{recording.profile.SLOT}
        bne deny
        movs r0, #3
        bx lr
    deny:
        movs r0, #0
        bx lr
    ''', (recording.SHAPE,))
    # Reuse the original Start/Stop tails. Their first branch was replaced,
    # so recreate its decision locally before dispatching to the two tails.
    annex(TAIL, END, f'''
        cmp r2, #{FLUSH[1]}
        beq flush
        cmp r2, #1
        beq start
        b.w 0x081F0198
    start:
        b.w 0x081F018E
    flush:
        b.w {NATIVE_FLUSH}
    ''', (0x081F0198, 0x081F018E, NATIVE_FLUSH))
    for address in SHAPE_CALLS:
        replace(address, branch(address, 'bl', recording.SHAPE), branch(address, 'bl', SHAPE))
    replace(TAIL_BRANCH, bytes.fromhex('012a04d1'), branch(TAIL_BRANCH, 'b.w', TAIL))
    replace(FLUSH_ENTRY, struct.pack('<HHI', *FLUSH, NATIVE_FLUSH | 1),
            struct.pack('<HHI', *FLUSH, recording.ACQUIRE | 1))
    end = END - original.FLASH
    struct.pack_into('<II', image, 0x1FFF04, end - 0x20000, sum(image[0x20000:end]) & 0xFFFFFFFF)
    struct.pack_into('<I', image, 0x1FFF0C, sum(image[0x1FFF00:0x1FFF0C]))
    result = bytes(image)
    original.check_footer(result)
    return result
