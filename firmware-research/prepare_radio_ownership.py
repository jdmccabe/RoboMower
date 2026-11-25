"""Prepare a fixed read-only radio ownership diagnostic and exact restore."""
import argparse
import importlib.util
import json
import struct

import prepare_collector_diagnostics as original
import prepare_collector_read_workers as workers
import prepare_collector_settings_snapshot as snapshot
import decode_collector_capture as decoder


ROOT = original.ROOT
PRIVATE = ROOT / 'private/onboard-logging-20261103/radio-ownership-20261106-v2'
OUTPUT = PRIVATE / 'packages'
OPERATION = (4512, 2)
INDEX = 0x524D5501
ARGUMENT = struct.pack('<I', INDEX)
MAGIC = 0x31554D52
DISPATCH, LEGACY = 0x0802AC94, 0x0819D3DA
HANDLER, LIMIT = 0x081EF620, 0x081EF800
LOOKUP = 0x08036C54
CALLBACKS = (0x08046F2D, 0x0817D571, 0x08139399, HANDLER | 1)
FIELDS = (
    'magic', 'schema', 'link_queue', 'radio_queue', 'uart_queue', 'default_queue',
    'scheduler_flags', 'radio_flags', 'prevent_restart', 'iport_flags',
    'uart_base', 'uart_open', 'uart_tx_busy', 'uart_mode', 'baud', 'rx_buffer', 'tx_buffer',
    'rx_cr', 'rx_remaining', 'rx_peripheral', 'rx_memory',
    'tx_cr', 'tx_remaining', 'tx_peripheral', 'tx_memory',
    'uart_sr', 'uart_brr', 'uart_cr1', 'uart_cr2', 'uart_cr3',
    'irq_bank0', 'irq_bank1', 'boot_odr', 'reset_odr',
)
REPLY = struct.Struct('<' + 'I' * len(FIELDS))
READ_ADDRESSES = (
    0x200420BC, 0x20045CE0, 0x20045D04, 0x2000679C,
    0x20043CEC, 0x20043CF8, 0x20043D04, 0x20043D0C, 0x20043D08, 0x20043CFC, 0x20043D00,
    0x40026040, 0x40026044, 0x40026048, 0x4002604C,
    0x40026070, 0x40026074, 0x40026078, 0x4002607C,
    0x40004C00, 0x40004C08, 0x40004C0C, 0x40004C10, 0x40004C14,
    0xE000E100, 0xE000E104, 0x40020814, 0x40022414,
)
assert REPLY.size == 136 and len(READ_ADDRESSES) == len(FIELDS) - 6


def audit_model():
    raw = original.MODEL.read_bytes()
    decoder.require(decoder.sha(raw) == original.MODEL_SHA, 'Exact Main model required')
    model = json.loads(raw)['body']
    method, = decoder.method_index(model)[OPERATION]
    decoder.require(method['family'] + '.' + method['command'] == 'Scheduler.GetTaskInformation'
                    and method['loginLevels'] == ['IAUTHENTICATION_LEVEL_ADVANCED']
                    and method['inParams'] == [{'name': 'index', 'type': 'tSchedulerFreeRtosTif_TaskIndex'}],
                    'Native task getter differs')
    kind, = (row for row in model['types'] if row['name'] == 'tSchedulerFreeRtosTif_TaskIndex')
    decoder.require(kind['type'] == 'uint32', 'Native task-index width differs')


POLICY = f'''
    push.w {{r0-r7, lr}}
    sub sp, #4
    bl {original.TRAMPOLINE}
    str r0, [sp]
    cmp r0, #5
    bne.w done
    ldr r4, [sp, #4]
    ldr r0, [r4]
    bl {original.GET_LOGIN}
    cmp r0, #2
    bne.w done
    ldrh r0, [r4, #4]
    movw r1, #{OPERATION[0]}
    cmp r0, r1
    bne.w done
    ldrh r0, [r4, #6]
    cmp r0, #{OPERATION[1]}
    bne.w done
    ldrh r0, [r4, #10]
    cmp r0, #4
    bne.w done
    ldr r0, [r4, #12]
    cmp r0, #0
    beq.w done
    ldr r0, [r0]
    ldr r1, ={INDEX}
    cmp r0, r1
    bne.w done
    movs r0, #0
    str r0, [sp]
done:
    ldr r0, [sp]
    add sp, #8
    pop.w {{r1-r7, lr}}
    bx lr
    .ltorg
'''


def build(baseline):
    policy = importlib.util.spec_from_file_location('_radio_ownership_policy', original.__file__)
    isolated = importlib.util.module_from_spec(policy)
    policy.loader.exec_module(isolated)
    isolated.CODE, isolated.audit_model = POLICY, audit_model
    image = bytearray(isolated.build(baseline))
    table = DISPATCH - original.FLASH
    decoder.require(image[table:table + 12] == struct.pack('<HHII', *OPERATION, LEGACY | 1, 4),
                    'Native task dispatch differs')
    decoder.require(struct.unpack_from('<I', image, 0x08036F80 - original.FLASH)[0] == 0x20041FFC
                    and struct.unpack_from('<I', image, 0x08036F88 - original.FLASH)[0] == 0x20039930,
                    'Native task-lookup bindings differ')
    source = f'''
    push.w {{r4-r8, lr}}
    mov r4, r0
    mov r5, r1
    ldr r0, [r4]
    bl {original.GET_LOGIN}
    cmp r0, #2
    bne.w legacy
    ldrh r0, [r4, #10]
    cmp r0, #4
    bne.w refuse
    ldr r0, [r4, #12]
    cmp r0, #0
    beq.w refuse
    ldr r0, [r0]
    ldr r1, ={INDEX}
    cmp r0, r1
    bne.w refuse
    ldr r0, =0x20041ffc
    ldrb.w r0, [r0, #0xc2]
    cmp r0, #1
    bne.w refuse
    ldr r0, =0x20045ce0
    ldrb r1, [r0, #1]
    ldrb r0, [r0, #2]
    ands r0, r1
    cmp r0, #1
    bne.w refuse
    ldr r0, =0x2001deb0
    ldrb r0, [r0]
    cmp r0, #1
    bne.w refuse
    sub sp, #{REPLY.size}
    ldr r0, ={MAGIC}
    str r0, [sp]
    movs r0, #1
    str r0, [sp, #4]
'''
    for index, callback in enumerate(CALLBACKS, 2):
        source += f'''
    ldr r0, ={callback}
    bl {LOOKUP}
    str r0, [sp, #{index * 4}]
'''
    source += f'''
    add r6, sp, #24
    adr r7, fixed_reads
    movs r8, #{len(READ_ADDRESSES)}
read_next:
    ldr r0, [r7], #4
    ldr r0, [r0]
    str r0, [r6], #4
    subs r8, #1
    bne read_next
    mov r0, r4
    movs r1, #0
    movs r2, #{REPLY.size}
    mov r3, sp
    blx r5
    add sp, #{REPLY.size}
    pop.w {{r4-r8, pc}}
refuse:
    mov r0, r4
    movs r1, #1
    movs r2, #0
    movs r3, #0
    blx r5
    pop.w {{r4-r8, pc}}
legacy:
    mov r0, r4
    mov r1, r5
    pop.w {{r4-r8, lr}}
    ldr ip, ={LEGACY | 1}
    bx ip
    .ltorg
    .align 2
fixed_reads:
    .word {', '.join(hex(address) for address in READ_ADDRESSES)}
'''
    assembler = original.Ks(original.KS_ARCH_ARM, original.KS_MODE_THUMB | original.KS_MODE_LITTLE_ENDIAN)
    code = bytes(assembler.asm(source, addr=HANDLER)[0])
    start, end = HANDLER - original.FLASH, HANDLER - original.FLASH + len(code)
    decoder.require(start < end <= LIMIT - original.FLASH
                    and image[start:end] == b'\xff' * len(code), 'Radio helper exceeds its reserved slot')
    image[start:end] = code
    struct.pack_into('<I', image, table + 4, HANDLER | 1)
    struct.pack_into('<II', image, 0x1FFF04, end - 0x20000, sum(image[0x20000:end]) & 0xffffffff)
    struct.pack_into('<I', image, 0x1FFF0C, sum(image[0x1FFF00:0x1FFF0C]))
    original.check_footer(image)
    return bytes(image)


def prepare():
    build(original.BASELINE.read_bytes())
    spec = importlib.util.spec_from_file_location('_radio_ownership_package', snapshot.__file__)
    reuse = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(reuse)
    reuse.OUTPUT, reuse.build = OUTPUT, build
    package = reuse.package

    def distinct(mode):
        payload, metadata, before, target = package(mode)
        metadata.update(status='UNSIGNED_RADIO_OWNERSHIP_SNAPSHOT_ONLY',
                        payload_filename='cxu-' + decoder.sha(b'radio-ownership-v1/' + mode.encode() + payload)[:16] + '.bin')
        return payload, metadata, before, target

    reuse.package = distinct
    PRIVATE.mkdir(exist_ok=True)
    return reuse.prepare()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prepare', action='store_true')
    if parser.parse_args().prepare:
        manifest = prepare()
        print(json.dumps({mode: {key: row[key] for key in ('payload_filename', 'sha256', 'target_sha256')}
                          for mode, row in manifest['packages'].items()}))
    else:
        audit_model()
        print('RADIO_OWNERSHIP_METADATA_CHECKED_OFFLINE')
