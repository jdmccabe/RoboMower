"""Fixed, authenticated, read-only collector diagnostics; offline preparation only.

This is a new candidate, not an expansion of an accepted installer. No key,
Bluetooth, signing, upload, staging, activation or motion access is provided.
"""
import hashlib
import json
from pathlib import Path
import struct

from prepare_owner_installer import Ks, KS_ARCH_ARM, KS_MODE_THUMB, KS_MODE_LITTLE_ENDIAN
from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB

ROOT = Path(__file__).resolve().parent
BASELINE = ROOT / 'private/wireless-image-verification-20261030/artifacts/candidate-full.bin'
BASE_SHA = '0ec500488b7d636d635343cae0c2ccfb9d771582010e3ca7a86fb71c8a28ba45'
MODEL = ROOT / 'private/main-p21na-112-3-model.json'
MODEL_SHA = '02854e2f6a71734f86e19d0a6849434e6bc3e3fe7ef35f8717ed7166df9753b6'
FLASH, HOOK, HELPER, TRAMPOLINE = 0x08000000, 0x08032978, 0x081EF400, 0x081EF600
GET_LOGIN = 0x08031446
ACCESS_TABLE, ACCESS_COUNT = 0x08032C50, 0x605

# These are fixed RPC operations, not attribute IDs. No writable setting,
# acquisition trigger, subscription, clear, flush or deletion is admitted.
GLOBAL_GETTERS = {
    (5412, 0): 'GenericDataCollector.GetAvailable',
    (5412, 2): 'GenericDataCollector.GetEnabled',
    (5412, 4): 'GenericDataCollector.GetNumberOfChannels',
    (5412, 5): 'GenericDataCollector.GetMaxNumberOfChannels',
    (5412, 13): 'GenericDataCollector.GetInternalChannelSignatureCheckEnabled',
    (5412, 15): 'GenericDataCollector.GetInternalChannelLocked',
}
CHANNEL_GETTERS = {
    (5412, 7): 'GenericDataCollector.GetChannelCfg',
    (5412, 11): 'GenericDataCollector.GetChannelIsInternal',
    (5412, 12): 'GenericDataCollector.GetChannelIsUsed',
    (5412, 19): 'GenericDataCollector.GetState',
    (5612, 0): 'GenericDataCollector.GetDbgInfo',
}
CHANNELS = (8, 9)

# Run the unmodified decision first. Only its access-denied result can be
# changed, and only for an already authenticated service link. Ordinary native
# grants, fallback configuration and every non-allowlisted operation retain the
# original decision. This adds no login level and writes no authentication state.
CODE = f'''
    push.w {{r0-r7, lr}}
    sub sp, #4
    bl {TRAMPOLINE}
    str r0, [sp]
    cmp r0, #5
    bne.w done
    ldr r4, [sp, #4]
    ldr r0, [r4]
    bl {GET_LOGIN}
    cmp r0, #2
    bne.w done
    ldrh r5, [r4, #4]
    ldrh r6, [r4, #6]
    movw r0, #5412
    cmp r5, r0
    beq.w collector
    movw r0, #5612
    cmp r5, r0
    bne.w done
    cmp r6, #0
    beq.w indexed
    b.w done
collector:
    cmp r6, #0
    beq.w global_getter
    cmp r6, #2
    beq.w global_getter
    cmp r6, #4
    beq.w global_getter
    cmp r6, #5
    beq.w global_getter
    cmp r6, #13
    beq.w global_getter
    cmp r6, #15
    beq.w global_getter
    cmp r6, #7
    beq.w indexed
    cmp r6, #11
    beq.w indexed
    cmp r6, #12
    beq.w indexed
    cmp r6, #19
    beq.w indexed
    b.w done
global_getter:
    ldrh r0, [r4, #10]
    cmp r0, #0
    beq.w admit
    b.w done
indexed:
    ldrh r0, [r4, #10]
    cmp r0, #4
    bne.w done
    ldr r0, [r4, #12]
    cmp r0, #0
    beq.w done
    ldr r0, [r0]
    cmp r0, #8
    beq.w admit
    cmp r0, #9
    bne.w done
admit:
    movs r0, #0
    str r0, [sp]
done:
    ldr r0, [sp]
    add sp, #8
    pop.w {{r1-r7, lr}}
    bx lr
'''


def digest(data):
    return hashlib.sha256(data).hexdigest()


def check_footer(image):
    if len(image) != 0x200000:
        raise ValueError('Exact 2 MiB image required')
    version, length, body, footer = struct.unpack_from('<4I', image, 0x1FFF00)
    if (version != 1 or not 0 < length <= 0x1DFF00
            or sum(image[0x20000:0x20000 + length]) & 0xFFFFFFFF != body
            or sum(image[0x1FFF00:0x1FFF0C]) != footer):
        raise ValueError('Native application footer differs')


def audit_model():
    raw = MODEL.read_bytes()
    if digest(raw) != MODEL_SHA:
        raise ValueError('Exact Main metadata required')
    model = json.loads(raw)['body']
    wanted = GLOBAL_GETTERS | CHANNEL_GETTERS
    found = {}
    for method in model['methods']:
        protocol = {x['key']: int(x['value']) for x in method['protocol']}
        operation = (protocol['msgType'], protocol['subCmd'])
        if operation not in wanted:
            continue
        if operation in found or method['family'] + '.' + method['command'] != wanted[operation]:
            raise ValueError('Collector operation differs')
        inputs = method['inParams']
        expected = [] if operation in GLOBAL_GETTERS else [
            {'name': 'channel', 'type': 'tIGenericDataCollector_ChannelIndex'}]
        if inputs != expected or method['loginLevels'] != ['IAUTHENTICATION_LEVEL_ADVANCED']:
            raise ValueError('Collector schema/access metadata differs')
        found[operation] = method
    if set(found) != set(wanted):
        raise ValueError('Incomplete collector metadata')
    return found


def build(baseline):
    if digest(baseline) != BASE_SHA:
        raise ValueError('Exact accepted owner-enabled baseline required')
    check_footer(baseline)
    audit_model()
    assembler = Ks(KS_ARCH_ARM, KS_MODE_THUMB | KS_MODE_LITTLE_ENDIAN)

    def assemble(source, address):
        return bytes(assembler.asm(source, addr=address)[0])

    prologue = assemble('push.w {r4, r5, r6, r7, r8, lr}', HOOK)
    if len(prologue) != 4 or baseline[HOOK - FLASH:HOOK - FLASH + 4] != prologue:
        raise ValueError('Native access-policy prologue differs')
    helper = assemble(CODE, HELPER)
    trampoline = assemble('push.w {r4, r5, r6, r7, r8, lr}; b.w ' + hex(HOOK + 4), TRAMPOLINE)
    if not 0 < len(helper) <= TRAMPOLINE - HELPER or len(trampoline) != 8:
        raise ValueError('Fixed code-slot limits exceeded')
    # Independently check every absolute branch after label relaxation.
    decoder = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    calls = [i.op_str for i in decoder.disasm(helper, HELPER) if i.mnemonic == 'bl']
    if calls != ['#' + hex(TRAMPOLINE), '#' + hex(GET_LOGIN)]:
        raise ValueError('Helper call relocation differs')
    jump = list(decoder.disasm(trampoline, TRAMPOLINE))[-1]
    if jump.mnemonic != 'b.w' or jump.op_str != '#' + hex(HOOK + 4):
        raise ValueError('Original-policy trampoline relocation differs')
    if baseline[HELPER - FLASH:TRAMPOLINE - FLASH + 8] != b'\xff' * (TRAMPOLINE - HELPER + 8):
        raise ValueError('Reserved sector-23 code area is occupied')
    image = bytearray(baseline)
    allowed = set()

    def place(address, data):
        offset = address - FLASH
        positions = set(range(offset, offset + len(data)))
        if allowed & positions:
            raise ValueError('Overlapping patch slots')
        allowed.update(positions)
        image[offset:offset + len(data)] = data

    place(HOOK, assemble('b.w ' + hex(HELPER), HOOK))
    place(HELPER, helper)
    place(TRAMPOLINE, trampoline)
    end = TRAMPOLINE - FLASH + len(trampoline)
    place(0x081FFF04, struct.pack('<I', end - 0x20000))
    place(0x081FFF08, struct.pack('<I', sum(image[0x20000:end]) & 0xFFFFFFFF))
    place(0x081FFF0C, struct.pack('<I', sum(image[0x1FFF00:0x1FFF0C])))
    candidate = bytes(image)
    check_footer(candidate)
    changed = {n for n, (a, b) in enumerate(zip(baseline, candidate)) if a != b}
    if not changed <= allowed or not all(0x20000 <= n < 0x40000 or 0x1E0000 <= n < 0x200000 for n in changed):
        raise ValueError('Candidate escaped fixed sectors 5/23')
    return candidate
