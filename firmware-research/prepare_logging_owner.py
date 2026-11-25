"""Offline delta: E30 cycle fix and fixed native connection-owner helper.

No signing, package generation, credentials, radio or mower access. The old
controller, all its admission guards and its settings data remain byte exact.
"""
from hashlib import sha256
import json
import struct

import prepare_logging_cycle as cycle

controller = cycle.controller
ROOT = controller.native.ROOT
BUILD = ROOT / 'private/logging-network-owner-20261119/build-v2'
SHIM, LOW, HIGH = 0x081EA700, 0x081EA800, 0x081EC000
BASE_SHA = cycle.BEFORE_SHA


def artifacts():
    manifest = json.loads((BUILD / 'manifest.json').read_bytes())
    symbols = json.loads((BUILD / 'symbols.json').read_bytes())
    raw = (BUILD / 'owner.bin').read_bytes()
    require = controller.require
    require(manifest['status'] == 'UNINSTALLED_NATIVE_NETWORK_OWNER_OFFLINE_BUILD'
            and manifest['address'] == LOW and manifest['limit'] == HIGH
            and manifest['bytes'] == len(raw) and manifest['sha256'] == sha256(raw).hexdigest(),
            'Exact fixed helper build required')
    for name, digest in manifest['source_sha256'].items():
        require(sha256((ROOT / 'onboard_logger' / name).read_bytes()).hexdigest() == digest, 'Native helper source changed')
    require(sha256((BUILD / 'symbols.json').read_bytes()).hexdigest() == manifest['symbols_sha256'], 'Helper entry points changed')
    require(all(not manifest['sections'].get(n, {}).get('bytes') for n in ('.bss', '.data', '.noinit')),
            'No helper writable static storage')
    require(all(LOW <= symbols[n] < LOW + len(raw) for n in ('mlog_network_tick', 'mlog_network_event')),
            'Both fixed native entry points must lie in the compiled blob')
    return raw, symbols


def build(before):
    require = controller.require
    require(sha256(before).hexdigest() == BASE_SHA, 'Exact installed27ceaa preimage required')
    raw, symbols = artifacts()
    native = controller.native
    image = bytearray(cycle.build(before))
    decoder = native.Cs(native.CS_ARCH_ARM, native.CS_MODE_THUMB)
    counter_calls = [i.address for i in decoder.disasm(
        before[controller.TICK - controller.FLASH:controller.PATH - controller.FLASH], controller.TICK)
        if i.mnemonic == 'bl' and i.op_str == '#' + hex(controller.COUNTER)]
    require(len(counter_calls) == 1, 'Pinned maintenance counter call required')
    where, = counter_calls
    assembler = native.Ks(native.KS_ARCH_ARM, native.KS_MODE_THUMB | native.KS_MODE_LITTLE_ENDIAN)
    encode = lambda source, address: bytes(assembler.asm(source, addr=address)[0])
    shim = encode(f'''
        stmdb sp!, {{r0-r3, r6, r7, ip, lr}}
        ubfx r0, r6, #8, #8
        cmp r0, #3
        bne original
        mov r0, r7
        bl {symbols['mlog_network_tick']}
    original:
        ldmia sp!, {{r0-r3, r6, r7, ip, lr}}
        movw ip, #{(controller.COUNTER | 1) & 65535}
        movt ip, #{controller.COUNTER >> 16}
        bx ip
    ''', SHIM)
    require(len(shim) <= LOW - SHIM and len(raw) <= HIGH - LOW, 'Fixed annex bounds exceeded')
    for address, data in ((SHIM, shim), (LOW, raw)):
        offset = address - controller.FLASH
        require(before[offset:offset + len(data)] == b'\xff' * len(data), 'Native helper would overwrite an occupied annex')
        image[offset:offset + len(data)] = data
    branch = encode(f'bl {SHIM}', where)
    require(len(branch) == 4, 'Fixed counter-call replacement width required')
    at = where - controller.FLASH
    image[at:at + 4] = branch
    length = struct.unpack_from('<I', image, 0x1FFF04)[0]
    require(controller.FLASH + 0x20000 + length >= LOW + len(raw), 'Footer must cover every helper byte')
    struct.pack_into('<I', image, 0x1FFF08, sum(image[0x20000:0x20000 + length]) & 0xffffffff)
    struct.pack_into('<I', image, 0x1FFF0C, sum(image[0x1FFF00:0x1FFF0C]))
    native.check_footer(image)
    allowed = set(range(controller.TICK - controller.FLASH, controller.PATH - controller.FLASH))
    allowed |= set(range(SHIM - controller.FLASH, LOW - controller.FLASH + len(raw))) | set(range(0x1FFF08, 0x1FFF10))
    require(all(i in allowed for i, (a, b) in enumerate(zip(before, image)) if a != b), 'Owner delta escaped maintenance/annex/footer scope')
    return bytes(image)
