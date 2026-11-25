"""Build the corrected channel 8 image from the preserved first candidate."""
import argparse
import json
import struct

import prepare_collector_record_trial as first
from restore_collector_record_preflight import fields


cas, original = first.cas, first.original
ROOT = first.ROOT
PRIVATE = first.PRIVATE.with_name('collector-record-v2-20261105')
OUTPUT = PRIVATE / 'packages'
OP, arguments, prior_records = first.OP, first.arguments, first.prior_records
INITIAL_SHA = '1407805cd8e2cec7deb141f5e90c7740e051c5715932775f75f75ad8d88435b7'


def cache_extent(baseline):
    widths = [struct.unpack_from('<I', baseline, cas.TABLE - original.FLASH + i * 8 + 4)[0] for i in range(96)]
    # Settings initialization adds the alignment bytes from the encoded group
    # size, but native group offsets continue to use the raw descriptor sizes.
    size = sum(width + (-(width + (width + 6) // 7)) % 4 for width in widths)
    first.require(sum(widths) == 0x4396 and size == 0x4429, 'Pinned native settings layout differs')
    return size


def corrected_code(baseline, saved_records):
    old, data = cas.compile_helper(baseline, saved_records)
    assembler = original.Ks(original.KS_ARCH_ARM, original.KS_MODE_THUMB | original.KS_MODE_LITTLE_ENDIAN)
    dis = original.Cs(original.CS_ARCH_ARM, original.CS_MODE_THUMB)

    def asm(source, address=cas.ENTRY):
        return bytes(assembler.asm(source, addr=address)[0])

    targets = [int(ins.op_str.removeprefix('#'), 16) for ins in dis.disasm(old, cas.ENTRY) if ins.mnemonic == 'bl']
    compare, = set(target for target in targets if cas.ENTRY <= target < cas.DATA)
    first.require(targets.count(compare) == 3 and targets[-1] == cas.IS_VALID,
                  'Original native comparison layout differs')
    prefix = old[:compare - cas.ENTRY]
    raw_guard = asm('movw r1, #0x4396')
    first.require(prefix.count(raw_guard) == 1, 'Original cache-extent guard differs')
    prefix = prefix.replace(raw_guard, asm(f'movw r1, #{cache_extent(baseline)}'), 1)

    compare_code = asm(f'''
    push.w {{r9, lr}}
    mov.w r9, #0
compare_next:
    cmp r9, #1
    blo compare_field
    cmp r9, #4
    blo validate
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
    first.require([ins.op_str for ins in dis.disasm(compare_code, compare) if ins.mnemonic == 'bl']
                  == ['#' + hex(cas.IS_VALID)], 'Validity helper relocation differs')

    def tail(address):
        return f'movw ip, #{(address | 1) & 0xFFFF}\nmovt ip, #{address >> 16}\nbx ip'

    # Keep the three actual padding bytes while the mutex remains held.
    # The scratch record is above the inner native writer frame.
    save = compare + len(compare_code)
    original_tail = asm(tail(cas.LOCKED_WRITE))
    first.require(prefix.count(original_tail) == 1, 'Original locked write branch differs')
    prefix = prefix.replace(original_tail, asm(tail(save)), 1)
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
    ldrb r0, [r7, #1]
    strb.w r0, [sp, #1]
    ldrb r0, [r7, #2]
    strb.w r0, [sp, #2]
    ldrb r0, [r7, #3]
    strb.w r0, [sp, #3]
    mov r4, sp
    bl write_locked
    add sp, #100
    pop.w {{r4, r5, r6, r7, r8, sb, pc}}
write_locked:
    {cas.FRAME}
    sub sp, #12
    {tail(cas.LOCKED_WRITE)}
''', save)
    new = prefix + compare_code + preserve_code
    first.require(len(new) <= cas.DATA - cas.ENTRY, 'Corrected helper exceeds original code slot')
    return old, new, data


def build(baseline, saved_records):
    previous = first.build(baseline, saved_records)
    old, new, data = corrected_code(baseline, saved_records)
    start = cas.ENTRY - original.FLASH
    data_start = cas.DATA - original.FLASH
    first.require(previous[start:start + len(old)] == old and previous[data_start:data_start + len(data)] == data
                  and previous[start + len(old):start + len(new)] == b'\xff' * (len(new) - len(old)),
                  'Preserved candidate code layout differs')
    image = bytearray(previous)
    image[start:start + len(new)] = new
    end = data_start + len(data)
    struct.pack_into('<I', image, 0x1FFF08, sum(image[0x20000:end]) & 0xFFFFFFFF)
    struct.pack_into('<I', image, 0x1FFF0C, sum(image[0x1FFF00:0x1FFF0C]))
    result = bytes(image)
    original.check_footer(result)
    return result


def prepare():
    records = prior_records()
    baseline = original.BASELINE.read_bytes()
    first.require(original.digest(first.build(baseline, records)) == INITIAL_SHA, 'Exact rejected image required')
    reuse = first.prior.prior.old.isolated('prepare_collector_settings_snapshot.py', 'record_v2_packages')
    reuse.OUTPUT, reuse.build = OUTPUT, lambda baseline: build(baseline, records)
    base_package = reuse.package

    def package(mode):
        payload, metadata, before, target = base_package(mode)
        name = 'cxu-' + original.digest(b'collector-record-v2/' + mode.encode() + payload)[:16] + '.bin'
        metadata.update(status='UNSIGNED_CORRECTED_CHANNEL8_RECORD_WORKER', payload_filename=name)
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
        print('OFFLINE_CORRECTED_RECORD_IMAGE_BUILDER')
