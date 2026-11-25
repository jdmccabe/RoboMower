"""Offline preparation of a fixed, read-only settings snapshot diagnostic."""
import argparse
import importlib.util
import json
from pathlib import Path
import struct

import decode_collector_capture as decoder
import prepare_collector_diagnostics as original
import prepare_collector_read_workers as workers
from prepare_collector_channel8 import GROUP


ROOT = original.ROOT
PRIVATE = ROOT / 'private/onboard-logging-20261103/settings-snapshot-20261105'
OUTPUT = PRIVATE / 'packages'
SETTINGS_READ = (4804, 2)
HEAP_READ = (4512, 9)


def record_offset(index):
    if not 0 <= index < 12:
        raise ValueError('Settings record index outside the fixed group')
    return index * 84 + (4 if index < 8 else 8)


RECORD_CHUNKS = tuple(tuple((record_offset(index) + displacement, width)
                            for displacement, width in ((0, 40), (40, 40), (80, 4)))
                      for index in range(12))
READ_ARGUMENTS = frozenset(struct.pack('<III', GROUP, offset, width)
                           for record in RECORD_CHUNKS for offset, width in record)


def audit_model():
    original.audit_model()
    methods = decoder.method_index(decoder.model())
    setting, = methods[SETTINGS_READ]
    heap, = methods[HEAP_READ]
    for method, name in ((setting, 'Settings.Get'), (heap, 'Scheduler.GetHeapStats')):
        decoder.require(method['family'] + '.' + method['command'] == name
                        and method['loginLevels'] == ['IAUTHENTICATION_LEVEL_ADVANCED'],
                        'Native getter identity or access level differs')
    decoder.require(setting['inParams'] == [{'name': 'moduleId', 'type': 'tFileId'},
                                            {'name': 'offset', 'type': 'uint32'},
                                            {'name': 'size', 'type': 'uint32'}]
                    and setting['outParams'] == [{'name': 'parameter', 'type': 'byteArray', 'length': '40'}],
                    'Native settings getter layout differs')
    decoder.require(not heap['inParams'] and [(item['name'], item['type']) for item in heap['outParams']]
                    == [(name, 'uint32') for name in ('total', 'free', 'minimumEverFree')],
                    'Native heap getter layout differs')


def build(baseline):
    # Reuse the tested baseline, prologue, footer and sector fences. Keep the
    # older policy module and the sealed physical result reproducible.
    spec = importlib.util.spec_from_file_location('_settings_snapshot_policy', original.__file__)
    isolated = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(isolated)
    isolated.audit_model = audit_model
    isolated.CODE = workers.replace_once(isolated.CODE, '    movw r0, #5412\n', '''
    movw r0, #4804
    cmp r5, r0
    beq.w settings_read
    movw r0, #4512
    cmp r5, r0
    bne heap_other
    cmp r6, #9
    beq.w global_getter
    b.w done
heap_other:
    movw r0, #5412
''')
    isolated.CODE = workers.replace_once(isolated.CODE, 'admit:\n', f'''
    b.w admit
settings_read:
    cmp r6, #2
    bne.w done
    ldrh r0, [r4, #10]
    cmp r0, #12
    bne.w done
    ldr r7, [r4, #12]
    cmp r7, #0
    beq.w done
    ldr r0, [r7]
    movw r2, #{GROUP}
    cmp r0, r2
    bne.w done
    ldr r1, [r7, #4]
    ldr r2, [r7, #8]
    cmp r2, #40
    beq settings_scan
    cmp r2, #4
    bne.w done
    subs r1, #80
settings_scan:
    movs r7, #12
    movs r0, #4
settings_next:
    cmp r1, r0
    beq admit
    cmp r2, #40
    bne settings_advance
    adds r3, r0, #40
    cmp r1, r3
    beq admit
settings_advance:
    adds r0, #84
    subs r7, #1
    beq done
    cmp r7, #4
    bne settings_next
    adds r0, #4
    b settings_next
admit:
''')
    return isolated.build(baseline)


def package(mode):
    if mode not in ('diagnostic', 'restore'):
        raise ValueError('Only the snapshot image and exact baseline restore are admitted')
    baseline = original.BASELINE.read_bytes()
    candidate = build(baseline)
    before, target = (baseline, candidate) if mode == 'diagnostic' else (candidate, baseline)
    builder = workers.isolated_builder()
    builder.diagnostic = build
    payload, metadata = builder.build(baseline, target)
    decoder.require(payload[0x1000:] == b''.join(target[offset:offset + 0x20000]
                                               for _, offset in workers.SECTORS),
                    'Payload afterimage differs')
    # The restore payload can match an older signed worker. Separate names let
    # the transfer require absence without overwriting earlier cached files.
    name = 'cxu-' + decoder.sha(b'settings-snapshot-v1/' + mode.encode() + payload)[:16] + '.bin'
    metadata.update(status='UNSIGNED_SNAPSHOT_WORKER_OFFLINE_ONLY', payload_filename=name,
                    expected_before_sha256=decoder.sha(before), target_sha256=decoder.sha(target),
                    adapter=builder.collector_adapter)
    return payload, metadata, before, target


def prepare():
    OUTPUT.mkdir()
    manifest = {'status': 'UNSIGNED_SNAPSHOT_PAIR_OFFLINE_ONLY', 'packages': {}}
    for mode in ('diagnostic', 'restore'):
        payload, metadata, before, target = package(mode)
        directory = OUTPUT / mode
        directory.mkdir()
        (directory / metadata['payload_filename']).write_bytes(payload)
        (directory / 'expected-before.bin').write_bytes(before)
        (directory / 'target-full.bin').write_bytes(target)
        manifest['packages'][mode] = metadata
    (OUTPUT / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    return manifest


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prepare', action='store_true')
    if parser.parse_args().prepare:
        result = prepare()
        print(json.dumps({mode: {'name': item['payload_filename'], 'sha256': item['sha256'],
                                 'image': item['target_sha256']}
                          for mode, item in result['packages'].items()}, indent=2))
    else:
        audit_model()
        print('OFFLINE_FIXED_SNAPSHOT_METADATA_ONLY')
