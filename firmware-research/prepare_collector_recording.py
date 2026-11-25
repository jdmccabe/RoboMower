"""Build the fixed channel 8 recording image. No signing or mower access."""
import struct

import prepare_collector_channel8_native as profile_file
import prepare_collector_record_recovery as recovery


original, records = recovery.original, recovery.second.first
require = recovery.require
profile = recovery.cas.profile
PRIVATE = recovery.PRIVATE.with_name('collector-recording-20261105')
PROFILE_SHA = 'af738d512dcce78686b0c9b4642c1bbc95d330a3d5a4a47d9da86ad94d342cac'
START, STOP = (5612, 1), (5612, 2)
DISPATCH = {START: (0x080250E4, 0x081A4436), STOP: (0x080250F0, 0x081A4446)}
FILE_OPEN, FILE_CLOSE, MEMORY_OPEN = 0x0805018E, 0x080502B2, 0x0805016C
OPEN_CALLS, CLOSE_CALLS = (0x0807EC2E, 0x0807ECC6), (0x0807EC52, 0x0807ED00)
POLICY, SHAPE, ACQUIRE = 0x081F0000, 0x081F0060, 0x081F00C0
OPEN, CLOSE, PATH, BASEPATH, PROFILE = 0x081F0230, 0x081F02A0, 0x081F02E0, 0x081F0300, 0x081F0340
CFG = 0x080B6178
CHANNEL_CONTEXT = 0xC0685BF8 + 0xE40 * profile.SLOT


def contents():
    raw = profile_file.build_config()
    require(len(raw) == 885 and original.digest(raw) == PROFILE_SHA, 'Exact eight-command profile required')
    return raw


def build(baseline, prior_records):
    image = bytearray(recovery.build(baseline, prior_records))
    # Same proven four-padding-byte writer. Restore its narrowly scoped apply
    # selector for this apply/record/rollback pair.
    corrected = recovery.second.build(baseline, prior_records)
    low, high = records.SHAPE - original.FLASH, records.HANDLER - original.FLASH
    image[low:high] = corrected[low:high]
    raw = contents()
    asm = original.Ks(original.KS_ARCH_ARM, original.KS_MODE_THUMB | original.KS_MODE_LITTLE_ENDIAN)
    dis = original.Cs(original.CS_ARCH_ARM, original.CS_MODE_THUMB)

    def load(register, value):
        return f'movw {register}, #{value & 0xFFFF}\nmovt {register}, #{value >> 16}'

    def tail(value):
        return load('ip', value | 1) + '\nbx ip'

    def at(address, width):
        offset = address - original.FLASH
        return slice(offset, offset + width)

    def place(address, payload, limit):
        require(address + len(payload) <= limit and image[at(address, len(payload))] == b'\xff' * len(payload),
                'Recording annex slot occupied or too small')
        image[at(address, len(payload))] = payload

    def code(address, limit, source, calls=()):
        payload = bytes(asm.asm(source, addr=address)[0])
        require(tuple(int(ins.op_str[1:], 16) for ins in dis.disasm(payload, address) if ins.mnemonic == 'bl') == calls,
                'Recording annex call relocation differs')
        place(address, payload, limit)

    def branch(address, mnemonic, old, new):
        previous = list(dis.disasm(bytes(image[at(address, 4)]), address))
        require(len(previous) == 1 and previous[0].mnemonic == mnemonic and int(previous[0].op_str[1:], 16) == old,
                'Original recording hook anchor differs')
        patched = bytes(asm.asm(f'{mnemonic} {new:#x}', addr=address)[0])
        checked, = dis.disasm(patched, address)
        require(len(patched) == 4 and checked.mnemonic == mnemonic and int(checked.op_str[1:], 16) == new,
                'Recording hook relocation differs')
        image[at(address, 4)] = patched

    code(POLICY, SHAPE, f'''
        push {{r4, lr}}
        mov r4, r0
        bl {records.POLICY}
        cmp r0, #5
        bne done
        mov r0, r4
        bl {SHAPE}
        cbz r0, deny
        ldr r0, [r4]
        bl {original.GET_LOGIN}
        cmp r0, #2
        bne deny
        movs r0, #0
        b done
    deny:
        movs r0, #5
    done:
        pop {{r4, pc}}
    ''', (records.POLICY, SHAPE, original.GET_LOGIN))
    code(SHAPE, ACQUIRE, f'''
        ldrh r1, [r0, #4]
        movw r2, #{START[0]}
        cmp r1, r2
        bne invalid
        ldrh r1, [r0, #6]
        cmp r1, #1
        beq channel
        cmp r1, #2
        bne invalid
    channel:
        ldrh r2, [r0, #10]
        cmp r2, #4
        bne invalid
        ldr r2, [r0, #12]
        cbz r2, invalid
        ldr r2, [r2]
        cmp r2, #{profile.SLOT}
        bne invalid
        mov r0, r1
        bx lr
    invalid:
        movs r0, #0
        bx lr
    ''')
    # Space for the native configuration struct and all four possible chain
    # descriptors. Check the actual runtime profile, not just the settings file.
    code(ACQUIRE, OPEN, f'''
        push.w {{r4-r8, lr}}
        sub sp, #304
        mov r4, r0
        mov r5, r1
        ldr r0, [r4]
        bl {original.GET_LOGIN}
        cmp r0, #2
        bne legacy
        mov r0, r4
        bl {SHAPE}
        cmp r0, #0
        beq refuse
        mov r6, r0
        movs r0, #{profile.SLOT}
        bl {records.CHANNEL_INTERNAL}
        cmp r0, #0
        bne refuse
        movs r0, #{profile.SLOT}
        bl {records.CHANNEL_USED}
        cmp r0, #1
        bne refuse
        movs r0, #0
        str r0, [sp, #12]
        movs r0, #4
        str r0, [sp, #16]
        add r0, sp, #28
        str r0, [sp, #20]
        mov r1, sp
        movs r0, #{profile.SLOT}
        bl {CFG}
        cmp r0, #1
        bne refuse
        ldr r0, [sp]
        movw r1, #{profile.TIMING[0]}
        cmp r0, r1
        bne refuse
        ldr r0, [sp, #4]
        cmp r0, #{profile.TIMING[1]}
        bne refuse
        ldr r0, [sp, #8]
        cmp r0, #{profile.TIMING[2]}
        bne refuse
        ldr r0, [sp, #12]
        movw r1, #0x0101
        cmp r0, r1
        bne refuse
        ldr r0, [sp, #16]
        cmp r0, #1
        bne refuse
        {load('r7', CHANNEL_CONTEXT)}
        ldrb.w r0, [r7, #0x344]
        cmp r0, #0
        bne refuse
        add r7, sp, #32
        {load('r8', BASEPATH)}
    compare_path:
        ldrb r0, [r7], #1
        ldrb r1, [r8], #1
        cmp r0, r1
        bne refuse
        cmp r1, #0
        bne compare_path
        cmp r6, #2
        beq legacy
        bl {records.POWER}
        cmp r0, #1
        bne refuse
        bl {records.STATE}
        cmp r0, #2
        bne refuse
        bl {records.ERROR}
        cmp r0, #0
        bne refuse
        bl {records.DRIVER_OWNER}
        cbnz r0, refuse
    legacy:
        ldrh r2, [r4, #6]
        mov r0, r4
        mov r1, r5
        add sp, #304
        pop.w {{r4-r8, lr}}
        cmp r2, #1
        bne stop
        {tail(DISPATCH[START][1])}
    stop:
        {tail(DISPATCH[STOP][1])}
    refuse:
        mov r0, r4
        movs r1, #1
        movs r2, #0
        movs r3, #0
        blx r5
        add sp, #304
        pop.w {{r4-r8, pc}}
    ''', (original.GET_LOGIN, SHAPE, records.CHANNEL_INTERNAL, records.CHANNEL_USED, CFG,
          records.POWER, records.STATE, records.ERROR, records.DRIVER_OWNER))

    # These four call sites are the type-reader and command-loader only. The
    # stock parser itself consumes the immutable bytes through its memory mode.
    code(OPEN, CLOSE, f'''
        cbz r1, file_open
        push {{r0-r4, lr}}
        mov r3, r1
        {load('r4', PATH)}
    check_path:
        ldrb r0, [r3], #1
        ldrb r1, [r4], #1
        cmp r0, r1
        bne other_path
        cmp r1, #0
        bne check_path
        pop.w {{r0-r4, lr}}
        {load('r1', PROFILE)}
        movw r2, #{len(raw)}
        {tail(MEMORY_OPEN)}
    other_path:
        pop.w {{r0-r4, lr}}
    file_open:
        {tail(FILE_OPEN)}
    ''')
    code(CLOSE, PATH, f'''
        cbz r0, file_close
        ldr r1, [r0]
        {load('ip', PROFILE)}
        cmp r1, ip
        bne file_close
        movs r1, #0
        str r1, [r0]
        str r1, [r0, #4]
        str r1, [r0, #12]
        movs r1, #7
        strb.w r1, [r0, #0x108]
        movs r0, #1
        bx lr
    file_close:
        {tail(FILE_CLOSE)}
    ''')
    place(PATH, profile.COMMAND_PATH.encode('ascii') + b'\0', BASEPATH)
    place(BASEPATH, profile.BASE_PATH + b'\0', PROFILE)
    place(PROFILE, raw, 0x081F1000)
    branch(original.HOOK, 'b.w', records.POLICY, POLICY)
    for address in OPEN_CALLS:
        branch(address, 'bl', FILE_OPEN, OPEN)
    for address in CLOSE_CALLS:
        branch(address, 'bl', FILE_CLOSE, CLOSE)
    for operation, (address, native) in DISPATCH.items():
        require(image[at(address, 8)] == struct.pack('<HHI', *operation, native | 1),
                'Native recording dispatch differs')
        struct.pack_into('<I', image, address + 4 - original.FLASH, ACQUIRE | 1)

    end = PROFILE - original.FLASH + len(raw)
    struct.pack_into('<II', image, 0x1FFF04, end - 0x20000, sum(image[0x20000:end]) & 0xFFFFFFFF)
    struct.pack_into('<I', image, 0x1FFF0C, sum(image[0x1FFF00:0x1FFF0C]))
    result = bytes(image)
    original.check_footer(result)
    return result
