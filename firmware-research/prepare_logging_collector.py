"""Two-sector native logger controller, built from the accepted read-only image.

No package signing, hardware, files on the mower, settings write or acquisition.
The native parser reads the separately verified fixed profile from SPIFFS.
"""
import importlib.util
import struct

import logging_collector_profile as profile
import prepare_logging_access as access
import prepare_collector_record_v2 as corrected

native = access.native
FLASH = native.FLASH
BASE_SHA = '0582d7e64415ef611342ad8cf38ee70722de6639b070140e6825f33bb9fba9a5'
ENTRY, SHAPE, SETTINGS, ACQUIRE = 0x081E9000, 0x081E9100, 0x081E9200, 0x081E9400
MATCH, TICK, PATH = 0x081E9600, 0x081E9800, 0x081E9980
CAS_ENTRY, CAS_DATA, CAS_LIMIT = 0x081EA000, 0x081EA200, 0x081EA700
CONTEXT = 0xC0685BF8 + profile.SLOT * 0xE40
STATE, ERROR, DRIVER, POWER = 0x08082208, 0x0808227A, 0x080A9126, 0x0803EB66
INTERNAL, USED, CHANNEL_STATE = 0x080B63A6, 0x080B6412, 0x080B6640
COUNTER, FLUSH_NATIVE = 0x08080342, 0x080B6356
DISPATCH = {
    profile.CONTROL: (0x0802AD90, 0x081A3FA8, SETTINGS),
    (5612, 1): (0x080250E4, 0x081A4436, ACQUIRE),
    (5612, 2): (0x080250F0, 0x081A4446, ACQUIRE),
    (5412, 10): (0x0802614C, 0x08198BA2, ACQUIRE),
}


def require(value, message):
    if not value:
        raise ValueError(message)


def isolated(name):
    spec = importlib.util.spec_from_file_location('_continuous_' + name, native.ROOT / (name + '.py'))
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def cas_code(records):
    """Reuse the qualified writer, retaining all four native padding bytes."""
    cas = isolated('prepare_collector_record_cas')
    cas.ENTRY, cas.DATA, cas.LIMIT, cas.profile = CAS_ENTRY, CAS_DATA, CAS_LIMIT, profile
    second = isolated('prepare_collector_record_v2')
    second.cas = cas
    baseline = native.BASELINE.read_bytes()
    old, active, data = second.corrected_code(baseline, records)
    assembler = native.Ks(native.KS_ARCH_ARM, native.KS_MODE_THUMB | native.KS_MODE_LITTLE_ENDIAN)
    decoder = native.Cs(native.CS_ARCH_ARM, native.CS_MODE_THUMB)
    asm = lambda text, address=CAS_ENTRY: bytes(assembler.asm(text, addr=address)[0])
    tail = lambda address: f'movw ip, #{(address | 1) & 65535}\nmovt ip, #{address >> 16}\nbx ip'
    calls = [int(i.op_str[1:], 16) for i in decoder.disasm(old, CAS_ENTRY) if i.mnemonic == 'bl']
    compare, = set(target for target in calls if CAS_ENTRY <= target < CAS_DATA)
    require(calls.count(compare) == 3, 'Qualified cache comparison shape differs')
    save_marker = asm('sub sp, #88')
    require(active.count(save_marker) == 1, 'Qualified padding scratch differs')
    old_save = CAS_ENTRY + active.index(save_marker)
    prefix = active[:compare - CAS_ENTRY]
    old_tail = asm(tail(old_save))
    require(prefix.count(old_tail) == 1, 'Qualified locked-write tail differs')
    comparison = asm(f'''
        push.w {{r9, lr}}
        mov.w r9, #0
    next_byte:
        cmp r9, #1
        blo field
        cmp r9, #4
        blo validity
        cmp r9, #83
        beq validity
    field:
        ldrb r0, [r7]
        ldrb r1, [r5]
        cmp r0, r1
        bne mismatch
    validity:
        mov r0, r7
        bl {cas.IS_VALID}
        cbz r0, mismatch
        adds r7, #1
        adds r5, #1
        add.w r9, r9, #1
        cmp r9, #84
        it eq
        moveq.w r9, #0
        subs.w r8, r8, #1
        bne next_byte
        movs r0, #1
        pop.w {{r9, pc}}
    mismatch:
        movs r0, #0
        pop.w {{r9, pc}}
    ''', compare)
    save = compare + len(comparison)
    padding = '\n'.join(f'ldrb.w r0, [r7, #{p}]\nstrb.w r0, [sp, #{p}]' for p in (1, 2, 3, 83))
    preserve = asm(f'''
        sub sp, #88
        mov r0, sp
        mov r1, r4
        movs r2, #84
    copy:
        ldrb r3, [r1], #1
        strb r3, [r0], #1
        subs r2, #1
        bne copy
        {padding}
        mov r4, sp
        bl locked
        add sp, #100
        pop.w {{r4-r8, sb, pc}}
    locked:
        {cas.FRAME}
        sub sp, #12
        {tail(cas.LOCKED_WRITE)}
    ''', save)
    code = prefix.replace(old_tail, asm(tail(save)), 1) + comparison + preserve
    require(len(code) <= CAS_DATA - CAS_ENTRY and CAS_DATA + len(data) <= CAS_LIMIT,
            'Fixed collector cache annex exceeds bounds')
    return code, data


def build(baseline, records):
    require(access.sha(baseline) == BASE_SHA, 'Exact accepted read-only logging image required')
    native.check_footer(baseline)
    image = bytearray(baseline)
    asm = native.Ks(native.KS_ARCH_ARM, native.KS_MODE_THUMB | native.KS_MODE_LITTLE_ENDIAN)
    decoder = native.Cs(native.CS_ARCH_ARM, native.CS_MODE_THUMB)
    allowed = set()

    def load(reg, value):
        return f'movw {reg}, #{value & 65535}\nmovt {reg}, #{value >> 16}'

    def tail(address):
        return load('ip', address | 1) + '\nbx ip'

    def replace(address, old, new):
        offset = address - FLASH
        require(len(old) == len(new) and image[offset:offset + len(old)] == old,
                'Fixed logging-controller anchor differs')
        positions = set(range(offset, offset + len(new)))
        require(not allowed & positions, 'Overlapping logging-controller patch')
        allowed.update(positions)
        image[offset:offset + len(new)] = new

    def place(address, value, limit):
        require(address + len(value) <= limit, 'Logging-controller slot is too small')
        replace(address, b'\xff' * len(value), value)

    def code(address, limit, text, calls=()):
        value = bytes(asm.asm(text, addr=address)[0])
        require(tuple(int(i.op_str[1:], 16) for i in decoder.disasm(value, address) if i.mnemonic == 'bl') == tuple(calls),
                'Logging-controller call relocation differs')
        place(address, value, limit)

    code(ENTRY, SHAPE, f'''
        push {{r4, lr}}
        mov r4, r0
        bl {access.ENTRY}
        cmp r0, #5
        bne done
        mov r0, r4
        bl {SHAPE}
        cbz r0, deny
        cmp r0, #3
        beq allow
        ldr r0, [r4]
        bl {native.GET_LOGIN}
        cmp r0, #2
        bne deny
    allow:
        movs r0, #0
        b done
    deny:
        movs r0, #5
    done:
        pop {{r4, pc}}
    ''', (access.ENTRY, SHAPE, native.GET_LOGIN))

    # Modes 1/2 are fixed cache apply/restore; 3 is the bounded public
    # maintenance receipt. Modes 4/5/6 select only channel-8 start/stop/flush.
    code(SHAPE, SETTINGS, f'''
        ldrh r1, [r0, #4]
        ldrh r2, [r0, #6]
        ldrh r3, [r0, #10]
        ldr r0, [r0, #12]
        cbz r0, invalid
        movw ip, #4804
        cmp r1, ip
        bne acquisition
        cmp r2, #3
        bne invalid
        cmp r3, #8
        bne invalid
        ldr r1, [r0]
        {load('ip', profile.TOKEN)}
        cmp r1, ip
        bne invalid
        ldr r0, [r0, #4]
        cmp r0, #1
        blo invalid
        cmp r0, #3
        bls done
        b invalid
    acquisition:
        cmp r3, #4
        bne invalid
        ldr r0, [r0]
        cmp r0, #8
        bne invalid
        movw ip, #5612
        cmp r1, ip
        bne flush
        cmp r2, #1
        beq start
        cmp r2, #2
        bne invalid
        movs r0, #5
        bx lr
    start:
        movs r0, #4
        bx lr
    flush:
        movw ip, #5412
        cmp r1, ip
        bne invalid
        cmp r2, #10
        bne invalid
        movs r0, #6
        bx lr
    invalid:
        movs r0, #0
    done:
        bx lr
    ''')

    code(SETTINGS, ACQUIRE, f'''
        push {{r3-r7, lr}}
        sub sp, #8
        mov r4, r0
        mov r5, r1
        bl {SHAPE}
        cmp r0, #3
        beq tick
        mov r6, r0
        ldr r0, [r4]
        bl {native.GET_LOGIN}
        cmp r0, #2
        bne legacy
        cmp r6, #1
        blo refuse
        cmp r6, #2
        bhi refuse
        bl {POWER}
        cmp r0, #1
        bne refuse
        bl {STATE}
        cmp r0, #2
        beq state_ok
        cmp r0, #5
        bne refuse
    state_ok:
        bl {ERROR}
        cbnz r0, refuse
        bl {DRIVER}
        cbnz r0, refuse
        movs r0, #8
        bl {INTERNAL}
        cbnz r0, refuse
        movs r0, #8
        mov r1, sp
        bl {CHANNEL_STATE}
        cmp r0, #1
        bne refuse
        ldrb.w r0, [sp]
        cbnz r0, refuse
        cmp r6, #2
        beq change
        movs r0, #8
        bl {USED}
        cbnz r0, refuse
    change:
        mov r0, r6
        bl {CAS_ENTRY}
        cmp r0, #1
        bne refuse
        movs r1, #0
        b reply
    refuse:
        movs r1, #1
    reply:
        mov r0, r4
        movs r2, #0
        movs r3, #0
        blx r5
        add sp, #8
        pop {{r3-r7, pc}}
    tick:
        mov r0, r4
        mov r1, r5
        add sp, #8
        pop.w {{r3-r7, lr}}
        {tail(TICK)}
    legacy:
        mov r0, r4
        mov r1, r5
        add sp, #8
        pop.w {{r3-r7, lr}}
        {tail(DISPATCH[profile.CONTROL][1])}
    ''', (SHAPE, native.GET_LOGIN, POWER, STATE, ERROR, DRIVER, INTERNAL, CHANNEL_STATE, USED, CAS_ENTRY))

    code(ACQUIRE, MATCH, f'''
        push {{r3-r7, lr}}
        mov r4, r0
        mov r5, r1
        ldr r0, [r4]
        bl {native.GET_LOGIN}
        cmp r0, #2
        bne legacy
        mov r0, r4
        bl {SHAPE}
        mov r6, r0
        cmp r6, #4
        blo refuse
        bl {MATCH}
        cbz r0, refuse
        cmp r6, #5
        beq legacy
        cmp r6, #6
        beq legacy
        bl {POWER}
        cmp r0, #1
        bne refuse
        bl {STATE}
        cmp r0, #2
        beq state_ok
        cmp r0, #5
        bne refuse
    state_ok:
        bl {ERROR}
        cbnz r0, refuse
        bl {DRIVER}
        cbnz r0, refuse
    legacy:
        ldrh r2, [r4, #4]
        ldrh r3, [r4, #6]
        movw ip, #5412
        cmp r2, ip
        beq flush
        cmp r3, #1
        beq start
        {load('ip', DISPATCH[(5612, 2)][1] | 1)}
        b selected
    start:
        {load('ip', DISPATCH[(5612, 1)][1] | 1)}
        b selected
    flush:
        {load('ip', DISPATCH[(5412, 10)][1] | 1)}
    selected:
        mov r0, r4
        mov r1, r5
        pop.w {{r3-r7, lr}}
        bx ip
    refuse:
        mov r0, r4
        movs r1, #1
        movs r2, #0
        movs r3, #0
        blx r5
        pop {{r3-r7, pc}}
    ''', (native.GET_LOGIN, SHAPE, MATCH, POWER, STATE, ERROR, DRIVER))

    path = profile.BASE_PATH.ljust(64, b'\0')
    code(MATCH, TICK, f'''
        {load('r0', CONTEXT)}
        ldr r1, [r0, #0x340]
        ldrb r2, [r0, #0x344]
        // used/enabled/autostart/remove-oldest are consecutive bytes 341..344.
        lsrs r1, r1, #8
        movw r3, #0x0101
        movt r3, #1
        cmp r1, r3
        bne invalid
        cmp r2, #1
        bne invalid
        ldr r1, [r0, #0x348]
        movw r2, #5000
        cmp r1, r2
        bne invalid
        ldr r1, [r0, #0x34c]
        cbnz r1, invalid
        ldr r1, [r0, #0x350]
        cmp r1, #64
        bne invalid
        ldrb r1, [r0, #4]
        cmp r1, #1
        bne invalid
        ldr r1, [r0]
        cbnz r1, invalid
        ldrb r1, [r0, #0xd4]
        cbnz r1, invalid
        ldrb r1, [r0, #0x1a4]
        cbnz r1, invalid
        ldrb r1, [r0, #0x274]
        cbnz r1, invalid
        add.w r0, r0, #0x88
        {load('r1', PATH)}
        movs r2, #64
    compare:
        ldrb r3, [r0], #1
        ldrb ip, [r1], #1
        cmp r3, ip
        bne invalid
        subs r2, #1
        bne compare
        movs r0, #1
        bx lr
    invalid:
        movs r0, #0
        bx lr
    ''')
    place(PATH, path, CAS_ENTRY)

    code(TICK, PATH, f'''
        push {{r3-r7, lr}}
        sub sp, #24
        mov r4, r0
        mov r5, r1
        bl {MATCH}
        cbz r0, refuse
        {load('r7', CONTEXT)}
        ldrb.w r0, [r7, #0xbe0]
        cmp r0, #6
        beq active
        cmp r0, #7
        bne refuse
    active:
        lsls r6, r0, #16
        ldr r0, [r4]
        bl {native.GET_LOGIN}
        orr.w r6, r6, r0, lsl #8
        ldr.w r7, [r7, #0xbf0]
        str r7, [sp, #8]
        cmp r7, #0
        beq counter
        // Fixed 32-step remainder; no division runtime or mutable timer RAM.
        mov r0, r7
        movs r1, #32
        movs r2, #0
    remainder:
        lsls r0, r0, #1
        adcs r2, r2, r2
        cmp r2, #{profile.FLUSH_CYCLES}
        it hs
        subhs r2, r2, #{profile.FLUSH_CYCLES}
        subs r1, #1
        bne remainder
        cbnz r2, counter
        orr.w r6, r6, #1
        movs r0, #8
        bl {FLUSH_NATIVE}
        cmp r0, #1
        it eq
        orreq.w r6, r6, #2
    counter:
        mov r0, sp
        movs r1, #40
        bl {COUNTER}
        str r6, [sp, #12]
        mov r0, r4
        movs r1, #0
        movs r2, #16
        mov r3, sp
        blx r5
        add sp, #24
        pop {{r3-r7, pc}}
    refuse:
        mov r0, r4
        movs r1, #1
        movs r2, #0
        movs r3, #0
        blx r5
        add sp, #24
        pop {{r3-r7, pc}}
    ''', (MATCH, native.GET_LOGIN, FLUSH_NATIVE, COUNTER))
    helper, data = cas_code(records)
    place(CAS_ENTRY, helper, CAS_DATA)
    place(CAS_DATA, data, CAS_LIMIT)
    for operation, (address, legacy, new) in DISPATCH.items():
        replace(address, struct.pack('<HHI', *operation, legacy | 1),
                struct.pack('<HHI', *operation, new | 1))
    encode = lambda source: bytes(asm.asm(source, addr=native.HOOK)[0])
    replace(native.HOOK, encode(f'b.w {access.ENTRY}'), encode(f'b.w {ENTRY}'))
    length = struct.unpack_from('<I', image, 0x1FFF04)[0]
    require(0x20000 + length > CAS_LIMIT - FLASH, 'Existing C1 extent must cover logger annex')
    replace(0x081FFF08, baseline[0x1FFF08:0x1FFF0C],
            struct.pack('<I', sum(image[0x20000:0x20000 + length]) & 0xffffffff))
    replace(0x081FFF0C, baseline[0x1FFF0C:0x1FFF10],
            struct.pack('<I', sum(image[0x1FFF00:0x1FFF0C])))
    result = bytes(image)
    native.check_footer(result)
    require(all(0x20000 <= i < 0x40000 or 0x1E0000 <= i < 0x200000
                for i in allowed), 'Logger escaped sectors 5 and 23')
    require(all(i in allowed for i, (a, b) in enumerate(zip(baseline, result)) if a != b),
            'Logger escaped its exact byte scope')
    return result
