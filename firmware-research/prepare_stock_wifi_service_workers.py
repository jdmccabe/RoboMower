"""Unsigned fixed sector5/23 Service-Wi-Fi candidate and exact restore.

Uses the existing worker implementation through its explicit geometry adapter.
No historical source/claim is modified. Nothing signs or accesses a mower.
"""
import argparse
import json
from pathlib import Path

import prepare_stock_wifi_service as patch
import prepare_collector_read_workers as workers


ROOT = patch.original.ROOT
SECTORS = workers.SECTORS


def build(mode):
    if mode not in ('diagnostic', 'restore'):
        raise ValueError('Only the fixed Service-Wi-Fi candidate and exact restore are supported')
    baseline = patch.original.BASELINE.read_bytes()
    candidate = patch.build(baseline)
    before, target = (baseline, candidate) if mode == 'diagnostic' else (candidate, baseline)
    builder = workers.isolated_builder()
    builder.diagnostic = patch.build
    payload, metadata = builder.build(baseline, target)
    if payload[0x1000:] != b''.join(target[offset:offset+0x20000] for _, offset in SECTORS):
        raise ValueError('Fixed worker afterimage differs')
    name = 'cxu-'+workers.sha(b'stock-wifi-service-v1/'+mode.encode()+payload)[:16]+'.bin'
    metadata.update(status='UNSIGNED_STOCK_WIFI_SERVICE_WORKER_OFFLINE_ONLY', payload_filename=name,
                    expected_before_sha256=workers.sha(before), target_sha256=workers.sha(target),
                    adapter=builder.collector_adapter)
    return payload, metadata, before, target


def prepare(output):
    output = output.resolve()
    if not output.is_relative_to((ROOT/'private').resolve()):
        raise ValueError('Unsigned packages must remain in excluded private storage')
    output.mkdir(parents=True, exist_ok=False)
    manifest = {'status': 'UNSIGNED_STOCK_WIFI_SERVICE_PAIR_OFFLINE_ONLY',
                'mower_contacted': False, 'signed': False, 'packages': {}}
    for mode in ('diagnostic', 'restore'):
        payload, metadata, before, target = build(mode)
        directory = output/mode
        directory.mkdir()
        (directory/metadata['payload_filename']).write_bytes(payload)
        (directory/'expected-before.bin').write_bytes(before)
        (directory/'target-full.bin').write_bytes(target)
        manifest['packages'][mode] = metadata
    manifest['source_sha256'] = {p.name: workers.sha(p.read_bytes()) for p in
                                (Path(__file__), Path(patch.__file__), Path(workers.__file__), patch.LAN_SOURCE)}
    (output/'manifest.json').write_text(json.dumps(manifest, indent=2)+'\n', encoding='utf-8')
    return manifest


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prepare', type=Path, required=True, help='New private directory for the unsigned fixed pair')
    result = prepare(parser.parse_args().prepare)
    print(json.dumps({'status': result['status'], 'signed': False, 'mower_contacted': False,
                      'packages': {mode: {'sha256': item['sha256'], 'name': item['payload_filename']}
                                   for mode, item in result['packages'].items()}}))
