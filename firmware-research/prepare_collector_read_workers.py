"""Offline fixed sector-5/23 diagnostic and exact-restore packages.

The old sector-6/23 workers and qualifications remain unchanged. The isolated
builder below explicitly adapts geometry, then requires fresh native tests.
Nothing is signed, uploaded, staged or installed here.
"""
import argparse
import hashlib
import importlib.util
import inspect
import json
from pathlib import Path

import prepare_collector_diagnostics as patch

ROOT = patch.ROOT
OUTPUT = ROOT / 'private/onboard-logging-20261103/collector-access-20261104/packages'
SECTORS = ((5, 0x20000), (23, 0x1E0000))


def sha(data):
    return hashlib.sha256(data).hexdigest()


def replace_once(source, before, after):
    if source.count(before) != 1:
        raise ValueError('Fixed worker source anchor differs: ' + before)
    return source.replace(before, after)


def isolated_builder():
    path = ROOT / 'prepare_ram_flash_worker.py'
    spec = importlib.util.spec_from_file_location('_collector_fixed_5_23_builder', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if module.SECTORS != ((6, 0x40000), (23, 0x1E0000)) or module.SIZE != 266240:
        raise ValueError('Original fixed worker geometry differs')
    source = module.CODE
    source = replace_once(source, '    movs r0, #6\n    str r0, [r10, #8]\n    ldr r0, =0x08040000',
                          '    movs r0, #5\n    str r0, [r10, #8]\n    ldr r0, =0x08020000')
    source = replace_once(source, '    ldr r3, =0x08040000', '    ldr r3, =0x08020000')
    if source.count('0x10132') != 2:
        raise ValueError('Original first-sector erase encodings differ')
    source = source.replace('0x10132', '0x1012a')
    source = replace_once(source,
        '    ldr r1, =0x40000\n    bl crc_feed\n    ldr r0, =0x08060000\n    ldr r1, =0x180000',
        '    ldr r1, =0x20000\n    bl crc_feed\n    ldr r0, =0x08040000\n    ldr r1, =0x1a0000')
    # Preserve the exact original builder apart from the corresponding outside
    # CRC slices. The payload layout, native guards, branch fixups and support
    # code are not generalized to arbitrary targets.
    build_source = replace_once(inspect.getsource(module.build),
        'outside=baseline[:0x40000]+baseline[0x60000:0x1E0000]',
        'outside=baseline[:0x20000]+baseline[0x40000:0x1E0000]')
    module.CODE = source
    module.SECTORS = SECTORS
    module.BASE_SHA = patch.BASE_SHA
    module.BASELINE = patch.BASELINE
    module.diagnostic = patch.build
    exec(compile(build_source, str(path) + ':collector-fixed-5-23', 'exec'), module.__dict__)
    module.collector_adapter = {
        'old_builder_sha256': sha(path.read_bytes()),
        'adapted_worker_template_sha256': sha(source.encode()),
        'adapted_build_function_sha256': sha(build_source.encode()),
        'geometry': [{'sector': n, 'offset': o} for n, o in SECTORS],
        'first_erase_encoding': '0x1012a',
    }
    return module


def build(mode):
    if mode not in ('diagnostic', 'restore'):
        raise ValueError('Only this fixed read-only patch and exact restore are supported')
    baseline = patch.BASELINE.read_bytes()
    candidate = patch.build(baseline)
    target = candidate if mode == 'diagnostic' else baseline
    builder = isolated_builder()
    payload, metadata = builder.build(baseline, target)
    if payload[0x1000:] != b''.join(target[o:o + 0x20000] for _, o in SECTORS):
        raise ValueError('Afterimage geometry differs')
    before = baseline if mode == 'diagnostic' else candidate
    metadata.update(status='UNSIGNED_COLLECTOR_READ_WORKER_NOT_INSTALLABLE',
                    purpose='Authenticated read-only collector status' if mode == 'diagnostic' else 'Exact owner-enabled baseline restore',
                    expected_before_sha256=sha(before), adapter=builder.collector_adapter)
    return payload, metadata, before, target


def prepare():
    if OUTPUT.exists():
        raise FileExistsError('Preserve previous package preparation')
    OUTPUT.mkdir()
    result = {'status': 'UNSIGNED_FIXED_5_23_PACKAGES_REQUIRE_FRESH_QUALIFICATION', 'packages': {}}
    for mode in ('diagnostic', 'restore'):
        payload, metadata, before, target = build(mode)
        directory = OUTPUT / mode
        directory.mkdir()
        name = 'cxu-' + sha(payload)[:16] + '.bin'
        (directory / name).write_bytes(payload)
        (directory / 'expected-before.bin').write_bytes(before)
        (directory / 'target-full.bin').write_bytes(target)
        for sector, offset in SECTORS:
            (directory / f'target-sector-{sector:02d}.bin').write_bytes(target[offset:offset + 0x20000])
        metadata['payload_filename'] = name
        (directory / 'manifest.json').write_text(json.dumps(metadata, indent=2) + '\n')
        result['packages'][mode] = metadata
    result['hardware_actions'] = 'NONE; no key, signature, upload, activation, restart or motion.'
    (OUTPUT / 'manifest.json').write_text(json.dumps(result, indent=2) + '\n')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prepare', action='store_true')
    args = parser.parse_args()
    if args.prepare:
        result = prepare()
        print(json.dumps({'status': result['status'], 'output': str(OUTPUT),
                          'payloads': {m: x['sha256'] for m, x in result['packages'].items()}}))
    else:
        raise SystemExit('Offline only. Use --prepare to retain unsigned fixed artifacts.')
