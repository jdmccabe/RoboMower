"""Prepare a fixed read-only native collector capacity diagnostic and restore."""
import argparse
import importlib.util
import json
import struct

import decode_collector_capture as decoder
import prepare_collector_settings_snapshot as snapshot


original, workers = snapshot.original, snapshot.workers
ROOT = original.ROOT
PRIVATE = snapshot.PRIVATE.with_name('collector-capacity-20261105')
OUTPUT = PRIVATE / 'packages'
SCHEDULER = snapshot.HEAP_READ
CAPACITY = (5776, 0)
REPLY = struct.Struct('<7IBBH')
DISPATCH, LEGACY, HANDLER, LIMIT = 0x0802863C, 0x081AD780, 0x081EF620, 0x081EF800
PROVIDER, HEAP_READY = 0x081AD7CC, 0x20046B14
POOL, SLOT_STRIDE, SLOT_COUNT = 0xC068EC84, 0xC2C, 11


def audit_model():
    original.audit_model()
    methods = decoder.method_index(decoder.model())
    for operation, name, types in (
        (SCHEDULER, 'Scheduler.GetHeapStats', ['uint32'] * 3),
        (CAPACITY, 'MemoryInfo.GetHeapEwarmStats', ['uint32'] * 7 + ['tPercentage']),
    ):
        method, = methods[operation]
        decoder.require(method['family'] + '.' + method['command'] == name and not method['inParams']
                        and method['loginLevels'] == ['IAUTHENTICATION_LEVEL_ADVANCED']
                        and [item['type'] for item in method['outParams']] == types,
                        'Native resource getter schema differs')


def build(baseline):
    policy = importlib.util.spec_from_file_location('_capacity_policy', original.__file__)
    isolated = importlib.util.module_from_spec(policy)
    policy.loader.exec_module(isolated)
    isolated.audit_model = audit_model
    isolated.CODE = workers.replace_once(isolated.CODE, '    movw r0, #5412\n', '''
    movw r0, #5776
    cmp r5, r0
    bne scheduler
    cmp r6, #0
    beq.w global_getter
    b.w done
scheduler:
    movw r0, #4512
    cmp r5, r0
    bne collector_other
    cmp r6, #9
    beq.w global_getter
    b.w done
collector_other:
    movw r0, #5412
''')
    image = bytearray(isolated.build(baseline))
    table = DISPATCH - original.FLASH
    start = HANDLER - original.FLASH
    decoder.require(image[table:table + 12] == struct.pack('<HHII', *CAPACITY, LEGACY | 1, 0),
                    'Native EWRAM dispatch entry differs')
    decoder.require(struct.unpack_from('<I', image, 0x080440CC - original.FLASH)[0] == HEAP_READY,
                    'Native heap initialization guard differs')
    # Keystone's default Thumb target omits DIV. Reuse the exact native encoding.
    division = image[0x1AD7B8:0x1AD7BC]
    decoder.require(division == bytes.fromhex('b0fbf1f0'), 'Native percentage calculation differs')
    code = f'''
    push {{r4-r6, lr}}
    mov r4, r0
    mov r5, r1
    ldr r0, [r4]
    bl {original.GET_LOGIN}
    cmp r0, #2
    bne legacy
    ldrh r0, [r4, #10]
    cmp r0, #0
    bne refuse
    ldr r0, ={HEAP_READY}
    ldr r0, [r0]
    cbz r0, refuse
    ldr r6, ={POOL}
    ldrb r0, [r6, #1]
    ldrb r1, [r6, #2]
    tst r0, r1
    beq refuse

    sub sp, #{REPLY.size}
    mov r0, sp
    bl {PROVIDER}
    ldr r1, [sp]
    ldr r0, [sp, #20]
    cmp r1, #0
    beq release_invalid
    cmp r0, r1
    bhi release_invalid
    lsrs r2, r1, #1
    movs r3, #100
    mla r0, r3, r0, r2
    .byte {', '.join(map(str, division))}
    strb.w r0, [sp, #28]
    movs r0, #1
    strb.w r0, [sp, #29]

    adds r6, #4
    movs r0, #0
    movs r1, #1
    movs r2, #{SLOT_COUNT}
    movw r3, #{SLOT_STRIDE}
next_slot:
    ldrb.w ip, [r6]
    cmp ip, #0
    beq empty
    orrs r0, r1
empty:
    add r6, r3
    lsls r1, r1, #1
    subs r2, #1
    bne next_slot
    strh.w r0, [sp, #30]
    mov r0, r4
    movs r1, #0
    movs r2, #{REPLY.size}
    mov r3, sp
    blx r5
    add sp, #{REPLY.size}
    pop {{r4-r6, pc}}

release_invalid:
    add sp, #{REPLY.size}
refuse:
    mov r0, r4
    movs r1, #1
    movs r2, #0
    movs r3, #0
    blx r5
    pop {{r4-r6, pc}}
legacy:
    mov r0, r4
    mov r1, r5
    pop.w {{r4-r6, lr}}
    movw ip, #{(LEGACY | 1) & 0xFFFF}
    movt ip, #{LEGACY >> 16}
    bx ip
    .ltorg
'''
    assembler = original.Ks(original.KS_ARCH_ARM, original.KS_MODE_THUMB | original.KS_MODE_LITTLE_ENDIAN)
    helper = bytes(assembler.asm(code, addr=HANDLER)[0])
    end = start + len(helper)
    decoder.require(start < end <= LIMIT - original.FLASH and image[start:end] == b'\xff' * len(helper),
                    'Capacity helper escaped its reserved space')
    dis = original.Cs(original.CS_ARCH_ARM, original.CS_MODE_THUMB)
    instructions = list(dis.disasm(helper, HANDLER))
    decoder.require([ins.op_str for ins in instructions if ins.mnemonic == 'bl']
                    == ['#' + hex(original.GET_LOGIN), '#' + hex(PROVIDER)],
                    'Capacity helper relocation differs')
    struct.pack_into('<I', image, table + 4, HANDLER | 1)
    image[start:end] = helper
    struct.pack_into('<II', image, 0x1FFF04, end - 0x20000, sum(image[0x20000:end]) & 0xFFFFFFFF)
    struct.pack_into('<I', image, 0x1FFF0C, sum(image[0x1FFF00:0x1FFF0C]))
    result = bytes(image)
    original.check_footer(result)
    return result


def prepare():
    # Keep the previous builder and its proof seal reproducible.
    spec = importlib.util.spec_from_file_location('_capacity_package', snapshot.__file__)
    reuse = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(reuse)
    reuse.OUTPUT, reuse.build = OUTPUT, build
    package = reuse.package

    def distinct_package(mode):
        payload, metadata, before, target = package(mode)
        metadata.update(status='UNSIGNED_CAPACITY_WORKER_OFFLINE_ONLY',
                        payload_filename='cxu-' + decoder.sha(b'collector-capacity-v1/' + mode.encode() + payload)[:16] + '.bin')
        return payload, metadata, before, target

    reuse.package = distinct_package
    PRIVATE.mkdir(exist_ok=True)
    return reuse.prepare()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prepare', action='store_true')
    if parser.parse_args().prepare:
        print(json.dumps(prepare(), indent=2))
    else:
        audit_model()
        print('OFFLINE_CAPACITY_METADATA_ONLY')
