"""Build an exact recovery-only image for the active corrected settings test."""
import argparse
import json
import struct

import prepare_collector_record_v2 as second


ROOT, cas, original = second.ROOT, second.cas, second.original
PRIVATE = second.PRIVATE.with_name('collector-record-recovery-20261105')
OUTPUT = PRIVATE / 'packages'
SOURCE_SHA = '05e3c096845a882ae920b1e63abdd1531071fdbfb78fa4e6a44f92820fcb3865'
OP, arguments, prior_records = second.OP, second.arguments, second.prior_records
cache_extent = second.cache_extent
PADDING = (1, 2, 3, 83)
require = second.first.require


def fields(value):
    return second.fields(value)[:-1]


def padding(value):
    return value[1:4] + value[83:84]


def build(baseline, saved_records):
    source = second.build(baseline, saved_records)
    old, active, data = second.corrected_code(baseline, saved_records)
    assembler = original.Ks(original.KS_ARCH_ARM, original.KS_MODE_THUMB | original.KS_MODE_LITTLE_ENDIAN)
    decoder = original.Cs(original.CS_ARCH_ARM, original.CS_MODE_THUMB)

    def asm(text, address=cas.ENTRY):
        return bytes(assembler.asm(text, addr=address)[0])

    def tail(address):
        return f'movw ip, #{(address | 1) & 0xFFFF}\nmovt ip, #{address >> 16}\nbx ip'

    calls = [int(i.op_str.removeprefix('#'), 16) for i in decoder.disasm(old, cas.ENTRY) if i.mnemonic == 'bl']
    compare, = set(target for target in calls if cas.ENTRY <= target < cas.DATA)
    require(calls.count(compare) == 3, 'Scoped writer comparison layout differs')
    old_save_marker = asm('sub sp, #88')
    require(active.count(old_save_marker) == 1, 'Scoped writer scratch frame differs')
    old_save = cas.ENTRY + active.index(old_save_marker)
    prefix = active[:compare - cas.ENTRY]
    old_tail = asm(tail(old_save))
    require(prefix.count(old_tail) == 1, 'Scoped writer tail differs')

    compare_code = asm(f'''
    push.w {{r9, lr}}
    mov.w r9, #0
compare_next:
    cmp r9, #1
    blo compare_field
    cmp r9, #4
    blo validate
    cmp r9, #83
    beq validate
compare_field:
    ldrb r0, [r7]
    ldrb r1, [r5]
    cmp r0, r1
    bne mismatch
validate:
    mov r0, r7
    bl {cas.IS_VALID}
    cbz r0, mismatch
    adds r7, #1
    adds r5, #1
    add.w r9, r9, #1
    cmp r9, #{cas.profile.RECORD_BYTES}
    bne same_record
    mov.w r9, #0
same_record:
    subs.w r8, r8, #1
    bne compare_next
    movs r0, #1
    pop.w {{r9, pc}}
mismatch:
    movs r0, #0
    pop.w {{r9, pc}}
''', compare)
    require([i.op_str for i in decoder.disasm(compare_code, compare) if i.mnemonic == 'bl'] == ['#' + hex(cas.IS_VALID)],
            'Recovery validity helper relocation differs')
    save = compare + len(compare_code)
    pad_copy = '\n'.join(f'    ldrb.w r0, [r7, #{offset}]\n    strb.w r0, [sp, #{offset}]' for offset in PADDING)
    preserve_code = asm(f'''
    sub sp, #88
    mov r0, sp
    mov r1, r4
    movs r2, #{cas.profile.RECORD_BYTES}
copy_next:
    ldrb r3, [r1], #1
    strb r3, [r0], #1
    subs r2, #1
    bne copy_next
{pad_copy}
    mov r4, sp
    bl write_locked
    add sp, #100
    pop.w {{r4, r5, r6, r7, r8, sb, pc}}
write_locked:
    {cas.FRAME}
    sub sp, #12
    {tail(cas.LOCKED_WRITE)}
''', save)
    code = prefix.replace(old_tail, asm(tail(save)), 1) + compare_code + preserve_code
    require(len(active) <= len(code) <= cas.DATA - cas.ENTRY, 'Recovery helper exceeds reserved space')

    image = bytearray(source)
    start = cas.ENTRY - original.FLASH
    require(image[start:start + len(active)] == active
            and image[start + len(active):start + len(code)] == b'\xff' * (len(code) - len(active)),
            'Original active helper extent differs')
    image[start:start + len(code)] = code
    shape = second.first.SHAPE - original.FLASH
    handler = second.first.HANDLER - original.FLASH
    shape_code = bytes(image[shape:handler])
    allow_apply = asm(f'cmp r0, #{cas.APPLY}')
    require(shape_code.count(allow_apply) == 1, 'Original service shape selector differs')
    image[shape:handler] = shape_code.replace(allow_apply, asm(f'cmp r0, #{cas.RESTORE}'), 1)
    end = cas.DATA - original.FLASH + len(data)
    struct.pack_into('<I', image, 0x1FFF08, sum(image[0x20000:end]) & 0xFFFFFFFF)
    struct.pack_into('<I', image, 0x1FFF0C, sum(image[0x1FFF00:0x1FFF0C]))
    result = bytes(image)
    original.check_footer(result)
    return result


def prepare():
    records = prior_records()
    baseline = original.BASELINE.read_bytes()
    source = second.build(baseline, records)
    require(original.digest(source) == SOURCE_SHA, 'Exact active image required')
    reuse = second.first.prior.prior.old.isolated('prepare_collector_settings_snapshot.py', 'record_recovery_packages')
    reuse.OUTPUT, reuse.build = OUTPUT, lambda baseline: build(baseline, records)
    base_package = reuse.package

    def package(mode):
        payload, metadata, before, target = base_package(mode)
        if mode == 'diagnostic':
            before = source
        name = 'cxu-' + original.digest(b'collector-record-recovery/' + mode.encode() + payload)[:16] + '.bin'
        metadata.update(status='UNSIGNED_FIXED_RECORD_RECOVERY_WORKER', payload_filename=name,
                        expected_before_sha256=original.digest(before))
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
        print('OFFLINE_FIXED_RECORD_RECOVERY_BUILDER')
