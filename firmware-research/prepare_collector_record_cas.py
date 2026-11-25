"""Assemble the exact channel 8 cache mutation for an isolated native proof.

The helper has no RPC dispatch entry, installer, or hardware access. Its caller
must separately qualify the stopped runtime state and an authenticated route.
"""
import struct

import prepare_collector_channel8 as profile
import prepare_collector_diagnostics as native


ENTRY, DATA, LIMIT = 0x081EF800, 0x081EFA00, 0x081EFF00
CONTEXT, TABLE = 0x20045F28, 0x08038A8C
LOCK, UNLOCK, IS_VALID = 0x0803722E, 0x080371F8, 0x0803847C
WRITER, LOCKED_WRITE = 0x08037FCC, 0x08038062
APPLY, RESTORE = 1, 2
RECORDS = 12
FRAME = 'push.w {r4, r5, r6, r7, r8, sb, lr}'


def compile_helper(baseline, saved_records):
    if native.digest(baseline) != native.BASE_SHA:
        raise ValueError('Exact accepted owner-enabled baseline required')
    width = profile.RECORD_BYTES
    slot = profile.SLOT
    if (len(saved_records) != RECORDS or any(len(record) != width for record in saved_records)
            or saved_records[slot][0] != 0):
        raise ValueError('Twelve exact prior records with unused channel 8 required')
    replacement = profile.channel_record()
    data = b''.join(saved_records) + replacement
    replacement_addr = DATA + RECORDS * width

    table = tuple(struct.unpack_from('<II', baseline, TABLE - native.FLASH + i * 8) for i in range(96))
    index = table.index((profile.GROUP, 1016))
    group_offset = sum(size for _, size in table[:index])
    total = sum(size for _, size in table)
    if (group_offset, total) != (0x12A2, 0x4396):
        raise ValueError('Native settings table layout differs')
    start, end = ENTRY - native.FLASH, DATA + len(data) - native.FLASH
    if end > LIMIT - native.FLASH or baseline[start:end] != b'\xff' * (end - start):
        raise ValueError('Reserved settings proof space is occupied')

    # Match the native writer's saved registers and 12-byte frame. Its tail
    # owns notification and unlock on success, so the mutex is held once.
    source = f'''
    {FRAME}
    sub sp, #12
    cmp r0, #{APPLY}
    blo.w refuse
    cmp r0, #{RESTORE}
    bhi.w refuse
    mov sb, r0
    movw r6, #{CONTEXT & 0xFFFF}
    movt r6, #{CONTEXT >> 16}
    ldrb.w r0, [r6, #0x26]
    cmp r0, #1
    bne.w refuse
    ldr r0, [r6, #0x20]
    cmp r0, #0
    beq.w refuse
    str r0, [sp]
    movs r1, #0
    bl {LOCK}
    cmp r0, #1
    bne.w refuse

    ldr r1, [sp]
    ldr r0, [r6, #0x20]
    cmp r0, r1
    bne.w unlock_refuse
    ldrb.w r0, [r6, #0x26]
    cmp r0, #1
    bne.w unlock_refuse
    ldr r0, [r6, #8]
    movw r1, #{total}
    cmp r0, r1
    bne.w unlock_refuse
    ldr r7, [r6]
    cmp r7, #0
    beq.w unlock_refuse
    ldr r0, [r6, #4]
    cmp r0, #0
    beq.w unlock_refuse

    movw r0, #{group_offset + 4}
    add r7, r0
    movw r5, #{DATA & 0xFFFF}
    movt r5, #{DATA >> 16}
    movw r8, #{slot * width}
    bl compare_bytes
    cbz r0, unlock_refuse
    adds r7, #4
    str r7, [sp, #4]
    str r5, [sp, #8]
    movw r0, #{replacement_addr & 0xFFFF}
    movt r0, #{replacement_addr >> 16}
    cmp sb, #{APPLY}
    beq use_replacement
    mov r4, r5
    mov r5, r0
    b compare_slot
use_replacement:
    mov r4, r0
compare_slot:
    movw r8, #{width}
    bl compare_bytes
    cbz r0, unlock_refuse
    ldr r5, [sp, #8]
    adds r5, #{width}
    movw r8, #{(RECORDS - slot - 1) * width}
    bl compare_bytes
    cbz r0, unlock_refuse

    ldr r7, [sp, #4]
    movs r5, #0
    mov.w sb, #0
    movw r8, #{width}
    movw ip, #{(LOCKED_WRITE | 1) & 0xFFFF}
    movt ip, #{LOCKED_WRITE >> 16}
    bx ip

unlock_refuse:
    ldr r0, [sp]
    bl {UNLOCK}
refuse:
    movs r0, #0
    add sp, #12
    pop.w {{r4, r5, r6, r7, r8, sb, pc}}

compare_bytes:
    push {{r3, lr}}
compare_next:
    ldrb r0, [r7]
    ldrb r1, [r5]
    cmp r0, r1
    bne mismatch
    mov r0, r7
    bl {IS_VALID}
    cbz r0, mismatch
    adds r7, #1
    adds r5, #1
    subs.w r8, r8, #1
    bne compare_next
    movs r0, #1
    pop {{r3, pc}}
mismatch:
    movs r0, #0
    pop {{r3, pc}}
'''
    assembler = native.Ks(native.KS_ARCH_ARM, native.KS_MODE_THUMB | native.KS_MODE_LITTLE_ENDIAN)
    frame = bytes(assembler.asm(FRAME, addr=WRITER)[0])
    if baseline[WRITER - native.FLASH:WRITER - native.FLASH + 4] != frame:
        raise ValueError('Native write frame differs')
    code = bytes(assembler.asm(source, addr=ENTRY)[0])
    dis = native.Cs(native.CS_ARCH_ARM, native.CS_MODE_THUMB)
    calls = [int(ins.op_str.removeprefix('#'), 16) for ins in dis.disasm(code, ENTRY) if ins.mnemonic == 'bl']
    if len(code) > DATA - ENTRY or [target for target in calls if target < ENTRY] != [LOCK, UNLOCK, IS_VALID]:
        raise ValueError('Settings proof helper relocation or size differs')
    return code, data
