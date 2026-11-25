"""Correct only the total-cycle load in the already installed logger image.

Offline image transform; no signing, package or hardware entrypoint. The old
controller source and its failed counter evidence remain unchanged.
"""
import struct

import prepare_logging_collector as controller

BEFORE_SHA = '27ceaadbddd4bb09774a02aef7b22db0366beeba68bbef0712eb9db634eafea2'
LOW, HIGH = controller.TICK, controller.PATH
NATIVE_DEBUG_ENTRY = 0x080B67C0
NATIVE_COUNTER_SLICE = (0x080B680A, 0x080B6816)


def build(before):
    require = controller.require
    require(controller.access.sha(before) == BEFORE_SHA, 'Exact installed logger preimage required')
    controller.native.check_footer(before)
    require(struct.unpack_from('<HHI', before, 0x250D8) == (5612, 0, 0x081A4401),
            'Pinned native debug-data producer required')
    assembler = controller.native.Ks(controller.native.KS_ARCH_ARM,
        controller.native.KS_MODE_THUMB | controller.native.KS_MODE_LITTLE_ENDIAN)
    encode = lambda source: bytes(assembler.asm(source)[0])
    old, new = encode('ldr.w r7, [r7, #0xbf0]'), encode('ldr.w r7, [r7, #0xe30]')
    begin, end = LOW - controller.FLASH, HIGH - controller.FLASH
    window = before[begin:end]
    require(len(old) == len(new) == 4 and window.count(old) == 1, 'One exact tick-cycle load required')
    where = begin + window.index(old)
    result = bytearray(before)
    result[where:where + 4] = new
    length = struct.unpack_from('<I', result, 0x1FFF04)[0]
    struct.pack_into('<I', result, 0x1FFF08, sum(result[0x20000:0x20000 + length]) & 0xffffffff)
    struct.pack_into('<I', result, 0x1FFF0C, sum(result[0x1FFF00:0x1FFF0C]))
    controller.native.check_footer(result)
    allowed = set(range(where, where + 4)) | set(range(0x1FFF08, 0x1FFF10))
    require(all(i in allowed for i, (a, b) in enumerate(zip(before, result)) if a != b), 'Cycle correction escaped exact load/footer scope')
    return bytes(result)
