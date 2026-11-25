"""Prepare/check matching recovery fixtures; never initializes an adapter.

Reuse the unchanged15-case mocked OpenOCD controller in an isolated namespace.
Both new candidate bytes and all fixture hashes belong to this qualification.
"""
import argparse
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import prepare_stock_wifi_service as patch
import prepare_stock_wifi_service_workers as package


ROOT = patch.original.ROOT
DIRECTORY = ROOT/'private/stock-wifi-service-20261113/recovery'


def fixture():
    path = ROOT/'collector_read_recovery.py'
    spec = importlib.util.spec_from_file_location('_stock_wifi_service_recovery_fixture', path)
    reuse = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(reuse)
    reuse.patch = SimpleNamespace(BASELINE=patch.original.BASELINE, BASE_SHA=patch.original.BASE_SHA,
                                  build=patch.build)
    reuse.package, reuse.DIRECTORY = package.workers, DIRECTORY
    return reuse


def prepare():
    reuse = fixture()
    metadata = reuse.prepare()
    for path in (Path(__file__), Path(patch.__file__), Path(package.__file__), patch.LAN_SOURCE):
        metadata['sources'][path.relative_to(ROOT).as_posix()] = reuse.digest(path.read_bytes())
    for path in (DIRECTORY/'fixtures').iterdir():
        metadata['generated'][path.relative_to(DIRECTORY).as_posix()] = reuse.digest(path.read_bytes())
    candidate = patch.build(patch.original.BASELINE.read_bytes())
    metadata['candidate_sha256'] = reuse.digest(candidate)
    if (DIRECTORY/'fixtures/candidate-candidate.bin').read_bytes() != candidate:
        raise ValueError('Recovery fixture does not contain this exact candidate')
    (DIRECTORY/'preparation.json').write_text(json.dumps(metadata, indent=2)+'\n', encoding='utf-8')
    return metadata


def check():
    return fixture().check()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--prepare', action='store_true')
    group.add_argument('--check', action='store_true')
    args = parser.parse_args()
    result = prepare() if args.prepare else check()
    print(json.dumps({'status': result['status'], 'directory': str(DIRECTORY),
                      'cases': result.get('cases'), 'hardware_access': False}))
    if args.check and result['native_exit_code'] != 0:
        raise SystemExit(1)
