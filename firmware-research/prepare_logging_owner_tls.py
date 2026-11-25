"""Correct the archived owner helper's TLS byte; offline image transform only.

Main112.3 Network.GetTlsEnabled reads context+D9. Context+DB is
Network.GetAvailableExternal. The archived helper tested DB at two sites.
Keep the archive and its old test evidence intact, and transform exactly those
two immediate operands plus the image footer. No guard is removed.
"""
from hashlib import sha256
import struct

import logging_owner_workers as previous

ROOT = previous.ROOT
FLASH = previous.patch.controller.FLASH
BASE_SHA = '0cf514d6935cbb88ed67fc2c59278beca41eb122d4a2b30c45b1de2c322fa8b1'
TLS_GETTER_LOAD, EXTERNAL_GETTER_LOAD = 0x08087596, 0x080874FC
SITES = (0x081EA8C6, 0x081EA9C8)


def build(before):
    native, require = previous.patch.controller.native, previous.scope.require
    require(sha256(before).hexdigest() == BASE_SHA, 'Exact installed0cf514 image required')
    native.check_footer(before)
    decoder = native.Cs(native.CS_ARCH_ARM, native.CS_MODE_THUMB)
    for address, operands in ((TLS_GETTER_LOAD, 'r0, [r0, #0xd9]'),
                              (EXTERNAL_GETTER_LOAD, 'r0, [r5, #0xdb]')):
        instruction, = decoder.disasm(before[address - FLASH:address - FLASH + 4], address)
        require(instruction.mnemonic == 'ldrb.w' and instruction.op_str == operands,
                'Pinned native TLS/external flag ABI required')
    owner, _ = previous.patch.artifacts()
    low = previous.patch.LOW
    # The compiled helper contains literal pools between functions. A linear
    # disassembly stops at those data bytes and misses later instructions.
    # Inspect halfword-aligned candidate encodings independently, then demand
    # the two pinned sites from the exact archived image.
    found = tuple(address for address in range(low, low + len(owner) - 3, 2)
        if any(i.mnemonic == 'ldrb.w' and i.op_str.endswith('#0xdb]')
               for i in decoder.disasm(before[address - FLASH:address - FLASH + 4], address)))
    require(found == SITES, 'Exactly two archived wrong-flag loads required')
    result = bytearray(before)
    for address in SITES:
        offset = address - FLASH
        require(before[offset + 2] == 0xDB, 'Pinned Thumb immediate encoding required')
        result[offset + 2] = 0xD9
        instruction, = decoder.disasm(bytes(result[offset:offset + 4]), address)
        require(instruction.mnemonic == 'ldrb.w' and instruction.op_str.endswith('#0xd9]'),
                'Only the TLS-byte operand may change')
    length = struct.unpack_from('<I', result, 0x1FFF04)[0]
    struct.pack_into('<I', result, 0x1FFF08, sum(result[0x20000:0x20000 + length]) & 0xffffffff)
    struct.pack_into('<I', result, 0x1FFF0C, sum(result[0x1FFF00:0x1FFF0C]))
    native.check_footer(result)
    allowed = {address - FLASH + 2 for address in SITES} | set(range(0x1FFF08, 0x1FFF10))
    require(all(offset in allowed for offset, (a, b) in enumerate(zip(before, result)) if a != b),
            'TLS correction escaped two loads and footer')
    return bytes(result)


def original():
    return previous.patch.build(previous.before.read_bytes())


if __name__ == '__main__':
    image = build(original())
    print(dict(status='UNINSTALLED_TLS_BYTE_CORRECTION', bytes=len(image),
               sha256=sha256(image).hexdigest(), hardware_contacted=False))
