"""Build two exact signed-worker inputs with a sparse terminal sector."""
import inspect
import json

import prepare_collector_read_workers as base
import prepare_collector_recording as patch
from prepare_ram_flash_worker import build as legacy_build


ROOT = patch.original.ROOT
OUTPUT = patch.PRIVATE / 'packages'
SECTORS = ((5, 0x20000), (7, 0x60000), (23, 0x1E0000))
TERMINAL_WINDOWS = ((0xF000, 0x2000), (0x1FF00, 0x100))
SIZE = 0x43100


def outside(image):
    return image[:0x20000] + image[0x40000:0x60000] + image[0x80000:0x1E0000]


def compact_body(image):
    end_sector = image[0x1E0000:]
    reconstructed = bytearray(b'\xff' * 0x20000)
    windows = []
    for start, width in TERMINAL_WINDOWS:
        value = end_sector[start:start + width]
        reconstructed[start:start + width] = value
        windows.append(value)
    patch.require(reconstructed == end_sector, 'Omitted terminal sector bytes are not erased')
    result = image[0x20000:0x40000] + image[0x60000:0x80000] + b''.join(windows)
    patch.require(len(result) == SIZE - 0x1000, 'Sparse worker source size differs')
    return result


def worker_builder(candidate):
    worker = base.isolated_builder()
    replace = base.replace_once
    code = replace(worker.CODE,
        '    ldr r0, =0x08040000\n    ldr r1, =0x1a0000\n    bl crc_feed',
        '''    ldr r0, =0x08040000
    ldr r1, =0x20000
    bl crc_feed
    ldr r0, =0x08080000
    ldr r1, =0x160000
    bl crc_feed''')
    code = replace(code, '    ldr r0, =0x20001000\n    ldr r1, =0x40000\n    bl crc_feed',
                   '    ldr r0, =0x20001000\n    ldr r1, =0x42100\n    bl crc_feed')
    code = replace(code, '    movs r0, #23\n    str r0, [r10, #8]\n    ldr r0, =0x081e0000\n    ldr r1, =0x20021000',
        '''    movs r0, #7
    str r0, [r10, #8]
    ldr r0, =0x08060000
    ldr r1, =0x20021000
    ldr r2, =0x1013a
    bl program_sector
    bl expand_terminal
    movs r0, #23
    str r0, [r10, #8]
    ldr r0, =0x081e0000
    ldr r1, =0x20001000''')
    code = replace(code, '    bne check_last\n    ldr r3, =0x1012a', '    bne check_seven\n    ldr r3, =0x1012a')
    code = replace(code, 'check_last:\n', '''check_seven:
    ldr r3, =0x08060000
    cmp r4, r3
    bne check_last
    ldr r3, =0x1013a
    cmp r6, r3
    beq target_ok
    b bad_target
check_last:
''')
    # Reuse the already-verified first source buffer only after both full
    # sectors are verified. The compact data never overlaps that buffer.
    code = replace(code, '\nprogram_sector:\n', '''
expand_terminal:
    ldr r0, =0x20001000
    ldr r1, =0x20021000
    mov.w r2, #-1
fill_erased:
    str r2, [r0], #4
    cmp r0, r1
    blo fill_erased
    ldr r0, =0x20041000
    ldr r1, =0x20010000
    ldr r2, =0x20043000
copy_annex:
    ldr r3, [r0], #4
    str r3, [r1], #4
    cmp r0, r2
    blo copy_annex
    ldr r1, =0x20020f00
    ldr r2, =0x20043100
copy_footer:
    ldr r3, [r0], #4
    str r3, [r1], #4
    cmp r0, r2
    blo copy_footer
    bx lr

program_sector:
''')
    source = inspect.getsource(legacy_build)
    source = replace(source, "body=b''.join(target[o:o+SECTOR_BYTES] for _,o in SECTORS)", 'body=compact_body(target)')
    source = replace(source, 'outside=baseline[:0x40000]+baseline[0x60000:0x1E0000]', 'outside=outside_bytes(baseline)')
    worker.CODE, worker.SECTORS, worker.SIZE = code, SECTORS, SIZE
    worker.diagnostic = lambda _: candidate
    worker.compact_body, worker.outside_bytes = compact_body, outside
    exec(compile(source, __file__ + ':sparse_worker', 'exec'), worker.__dict__)
    return worker


def package(baseline, candidate, mode):
    patch.require(mode in ('diagnostic', 'restore'), 'Fixed recording and restore images only')
    patch.require(outside(baseline) == outside(candidate), 'Candidate differs outside sectors 5, 7 and 23')
    before, target = (baseline, candidate) if mode == 'diagnostic' else (candidate, baseline)
    raw, meta = worker_builder(candidate).build(baseline, target)
    patch.require(len(raw) == SIZE and raw[0x1000:] == compact_body(target)
                  and 0x20000000 + len(raw) < 0x2004F000, 'Sparse staged data or stack boundary differs')
    name = 'cxu-' + base.sha(b'collector-recording/' + mode.encode() + raw)[:16] + '.bin'
    meta.update(status='UNSIGNED_FIXED_RECORDING_WORKER', payload_filename=name,
                expected_before_sha256=base.sha(before), terminal_windows=TERMINAL_WINDOWS)
    return raw, meta, before, target


def prepare():
    baseline = patch.original.BASELINE.read_bytes()
    candidate = patch.build(baseline, patch.recovery.prior_records())
    OUTPUT.mkdir(parents=True)
    result = {}
    for mode in ('diagnostic', 'restore'):
        raw, meta, before, target = package(baseline, candidate, mode)
        directory = OUTPUT / mode
        directory.mkdir()
        for name, data in ((meta['payload_filename'], raw), ('expected-before.bin', before), ('target-full.bin', target)):
            (directory / name).write_bytes(data)
        result[mode] = meta
    (OUTPUT / 'manifest.json').write_text(json.dumps(result, indent=2) + '\n')
    return result


if __name__ == '__main__':
    print(json.dumps(prepare(), indent=2))
