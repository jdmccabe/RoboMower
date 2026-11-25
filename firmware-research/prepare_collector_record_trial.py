"""Build the fixed service-only cache write and rollback image offline."""
import argparse
import json
from pathlib import Path
import struct

import collector_settings_snapshot_trial as prior
import prepare_collector_record_cas as cas
import prepare_collector_settings_snapshot as snapshot


ROOT = snapshot.ROOT
PRIVATE = snapshot.PRIVATE.with_name('collector-record-20261105')
OUTPUT = PRIVATE / 'packages'
OP = (4804, 3)
TOKEN = int.from_bytes(b'RCS8', 'little')
DISPATCH, LEGACY = 0x0802AD90, 0x081A3FA8
POLICY, SHAPE, HANDLER = 0x081EF620, 0x081EF680, 0x081EF700
STATE, ERROR, DRIVER_OWNER, POWER = 0x08082208, 0x0808227A, 0x080A9126, 0x0803EB66
CHANNEL_INTERNAL, CHANNEL_STATE, CHANNEL_USED = 0x080B63A6, 0x080B6640, 0x080B6412
original = snapshot.original
require = snapshot.decoder.require


def arguments(direction):
    if direction not in (cas.APPLY, cas.RESTORE):
        raise ValueError('Only fixed channel 8 apply and restore are supported')
    return struct.pack('<II', TOKEN, direction)


def prior_records():
    prior.preparation()
    claim = json.loads((prior.PRIVATE / 'snapshot-attempt.json').read_text())
    run = Path(claim['run']).resolve(strict=True)
    require(run.is_relative_to(prior.PRIVATE.resolve()), 'Owned snapshot required')
    raw = (run / 'result.json').read_bytes()
    public = json.loads((ROOT.parent / 'docs/verification/native-collector-settings-live-2026-11-05.json').read_text())
    require(prior.sha(raw) == public['live_snapshot']['result_sha256'], 'Prior exact live cache snapshot differs')
    record = json.loads(raw)
    require(record['status'] == 'EXACT_CACHED_SETTINGS_TWO_MATCHING_READ_SWEEPS' and len(record['records']) == 12,
            'Two matching prior reads of all 12 records required')
    records = []
    for index, row in enumerate(record['records']):
        value = bytes.fromhex(row['bytes_hex'])
        require(row['index'] == index and row['sha256'] == prior.sha(value), 'Prior record hash differs')
        records.append(value)
    return records


def build(baseline, records):
    image = bytearray(snapshot.build(baseline))
    method, = snapshot.decoder.method_index(snapshot.decoder.model())[OP]
    require(method['family'] + '.' + method['command'] == 'Settings.Set'
            and method['loginLevels'] == ['IAUTHENTICATION_LEVEL_ADVANCED']
            and method['inParams'][-1] == {'name': 'parameter', 'type': 'byteArray', 'length': '40'},
            'Exact original settings setter required')
    dispatch = DISPATCH - original.FLASH
    require(image[dispatch:dispatch + 12] == struct.pack('<HHII', *OP, LEGACY | 1, 0),
            'Original settings setter dispatch differs')
    code, data = cas.compile_helper(baseline, records)
    assembler = original.Ks(original.KS_ARCH_ARM, original.KS_MODE_THUMB | original.KS_MODE_LITTLE_ENDIAN)
    dis = original.Cs(original.CS_ARCH_ARM, original.CS_MODE_THUMB)

    def assemble(source, address, limit, expected_calls):
        helper = bytes(assembler.asm(source, addr=address)[0])
        require(address + len(helper) <= limit, 'Settings helper exceeds its slot')
        require([int(ins.op_str.removeprefix('#'), 16) for ins in dis.disasm(helper, address) if ins.mnemonic == 'bl']
                == expected_calls, 'Settings helper relocation differs')
        return helper

    def place(address, payload):
        start = address - original.FLASH
        require(image[start:start + len(payload)] == b'\xff' * len(payload), 'Settings annex is occupied')
        image[start:start + len(payload)] = payload

    policy = assemble(f'''
    push.w {{r1-r5, lr}}
    mov r4, r0
    bl {original.HELPER}
    cmp r0, #5
    bne done
    mov r0, r4
    bl {SHAPE}
    cbz r0, refuse
    ldr r0, [r4]
    bl {original.GET_LOGIN}
    cmp r0, #2
    bne refuse
    movs r0, #0
    b done
refuse:
    movs r0, #5
done:
    pop.w {{r1-r5, pc}}
''', POLICY, SHAPE, [original.HELPER, SHAPE, original.GET_LOGIN])
    shape = assemble(f'''
    ldrh r1, [r0, #4]
    movw r2, #{OP[0]}
    cmp r1, r2
    bne invalid
    ldrh r1, [r0, #6]
    cmp r1, #{OP[1]}
    bne invalid
    ldrh r1, [r0, #10]
    cmp r1, #8
    bne invalid
    ldr r0, [r0, #12]
    cbz r0, invalid
    ldr r1, [r0]
    movw r2, #{TOKEN & 0xFFFF}
    movt r2, #{TOKEN >> 16}
    cmp r1, r2
    bne invalid
    ldr r0, [r0, #4]
    cmp r0, #{cas.APPLY}
    blo invalid
    cmp r0, #{cas.RESTORE}
    bhi invalid
    bx lr
invalid:
    movs r0, #0
    bx lr
''', SHAPE, HANDLER, [])
    handler = assemble(f'''
    push {{r3-r7, lr}}
    sub sp, #8
    mov r4, r0
    mov r5, r1
    ldr r0, [r4]
    bl {original.GET_LOGIN}
    cmp r0, #2
    bne legacy
    mov r0, r4
    bl {SHAPE}
    cbz r0, refuse
    mov r6, r0
    bl {POWER}
    cmp r0, #1
    bne refuse
    bl {STATE}
    cmp r0, #2
    bne refuse
    bl {ERROR}
    cmp r0, #0
    bne refuse
    bl {DRIVER_OWNER}
    cmp r0, #0
    bne refuse
    movs r0, #8
    bl {CHANNEL_INTERNAL}
    cmp r0, #0
    bne refuse
    movs r0, #8
    mov r1, sp
    bl {CHANNEL_STATE}
    cmp r0, #1
    bne refuse
    ldrb.w r0, [sp]
    cbnz r0, refuse
    cmp r6, #{cas.RESTORE}
    beq change
    movs r0, #8
    bl {CHANNEL_USED}
    cmp r0, #0
    bne refuse
change:
    mov r0, r6
    bl {cas.ENTRY}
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
legacy:
    mov r0, r4
    mov r1, r5
    add sp, #8
    pop.w {{r3-r7, lr}}
    movw ip, #{(LEGACY | 1) & 0xFFFF}
    movt ip, #{LEGACY >> 16}
    bx ip
''', HANDLER, cas.ENTRY, [original.GET_LOGIN, SHAPE, POWER, STATE, ERROR, DRIVER_OWNER,
                           CHANNEL_INTERNAL, CHANNEL_STATE, CHANNEL_USED, cas.ENTRY])
    for address, payload in ((POLICY, policy), (SHAPE, shape), (HANDLER, handler), (cas.ENTRY, code), (cas.DATA, data)):
        place(address, payload)
    jump = bytes(assembler.asm('b.w ' + hex(POLICY), addr=original.HOOK)[0])
    instruction, = dis.disasm(jump, original.HOOK)
    require(instruction.mnemonic == 'b.w' and instruction.op_str == '#' + hex(POLICY), 'Policy branch differs')
    hook = original.HOOK - original.FLASH
    image[hook:hook + 4] = jump
    struct.pack_into('<I', image, dispatch + 4, HANDLER | 1)
    end = cas.DATA - original.FLASH + len(data)
    struct.pack_into('<II', image, 0x1FFF04, end - 0x20000, sum(image[0x20000:end]) & 0xFFFFFFFF)
    struct.pack_into('<I', image, 0x1FFF0C, sum(image[0x1FFF00:0x1FFF0C]))
    result = bytes(image)
    original.check_footer(result)
    return result


def prepare():
    records = prior_records()
    reuse = prior.prior.old.isolated('prepare_collector_settings_snapshot.py', 'collector_record_package')
    reuse.OUTPUT, reuse.build = OUTPUT, lambda baseline: build(baseline, records)
    original_package = reuse.package

    def package(mode):
        payload, metadata, before, target = original_package(mode)
        name = 'cxu-' + prior.sha(b'collector-record-v1/' + mode.encode() + payload)[:16] + '.bin'
        metadata.update(status='UNSIGNED_FIXED_CHANNEL8_RECORD_WORKER', payload_filename=name)
        return payload, metadata, before, target

    reuse.package = package
    PRIVATE.mkdir(exist_ok=True)
    return reuse.prepare()['packages']


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prepare', action='store_true')
    if parser.parse_args().prepare:
        packages = prepare()
        print(json.dumps({mode: {key: item[key] for key in ('payload_filename', 'sha256', 'target_sha256')}
                          for mode, item in packages.items()}, indent=2))
    else:
        print('OFFLINE_FIXED_RECORD_IMAGE_BUILDER')
