"""Prepare/check recovery for the exact unsigned native-delivery image, offline.

The existing fixed5/23 controller runs only against its synthetic OpenOCD
fixtures with noinit. No adapter/target init, radio, key or mower action exists.
"""
import argparse
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import prepare_native_delivery as package


def require(value, message):
    if not value:
        raise ValueError(message)


def fixture(packages, output):
    packages, output = Path(packages).resolve(), Path(output).resolve()
    root = (package.ROOT / 'private').resolve()
    require(packages.is_relative_to(root) and output.is_relative_to(root), 'Private package/recovery directories required.')
    manifest = json.loads((packages / 'manifest.json').read_bytes())
    require(manifest['baseline_sha256'] == package.BASE_SHA and manifest['sectors'] == [5, 23]
            and manifest['signed'] is False and manifest['encryption_added'] is False, 'Exact unsigned owner pair required.')
    for name, digest in manifest['source_sha256'].items():
        require(sha256((package.ROOT.parent / name).read_bytes()).hexdigest() == digest, 'Pair source changed: ' + name)
    before = (packages / 'diagnostic/expected-before.bin').read_bytes()
    target = (packages / 'diagnostic/target-full.bin').read_bytes()
    require(before == package.BASELINE.read_bytes() and sha256(before).hexdigest() == package.BASE_SHA
            and sha256(target).hexdigest() == manifest['target_sha256'], 'Pair image changed.')
    for mode, expected in (('diagnostic', target), ('restore', before)):
        metadata = manifest['packages'][mode]
        raw = (packages / mode / metadata['payload_filename']).read_bytes()
        require(len(raw) == 266240 and sha256(raw).hexdigest() == metadata['sha256']
                and raw[0x1000:] == b''.join(expected[offset:offset+0x20000] for _, offset in package.SECTORS),
                'Fixed worker payload changed.')
    path = package.ROOT / 'collector_read_recovery.py'
    spec = importlib.util.spec_from_file_location('_native_delivery_fixed_recovery', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.patch = SimpleNamespace(BASELINE=package.BASELINE, BASE_SHA=package.BASE_SHA,
                                   build=lambda data: target if data == before else None)
    module.package, module.DIRECTORY = package.workers, output
    return module, sha256((packages / 'manifest.json').read_bytes()).hexdigest(), manifest['target_sha256']


def prepare(packages, output):
    module, pair_digest, target_digest = fixture(packages, output)
    result = module.prepare()
    require(sha256((module.DIRECTORY / 'fixtures/candidate-candidate.bin').read_bytes()).hexdigest() == target_digest,
            'Recovery fixture has the wrong complete target.')
    result.update(owned_pair_manifest_sha256=pair_digest, target_sha256=target_digest)
    result['sources'][Path(__file__).name] = sha256(Path(__file__).read_bytes()).hexdigest()
    for path in (module.DIRECTORY / 'fixtures').iterdir():
        result['generated'][path.relative_to(module.DIRECTORY).as_posix()] = sha256(path.read_bytes()).hexdigest()
    (module.DIRECTORY / 'preparation.json').write_text(json.dumps(result, indent=2) + '\n')
    return result


def check(packages, output):
    module, pair_digest, target_digest = fixture(packages, output)
    locator = json.loads((module.DIRECTORY / 'preparation.json').read_bytes())
    require(locator['owned_pair_manifest_sha256'] == pair_digest and locator['target_sha256'] == target_digest,
            'Prepared recovery belongs to a different pair.')
    result = module.check()
    require(result['status'] == 'NEW_5_23_RECOVERY_15_OFFLINE_CASES_PASSED'
            and result['cases'] == 15 and result['hardware_access'] is False, 'Offline recovery did not pass.')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--packages', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--prepare', action='store_true')
    action.add_argument('--check', action='store_true')
    args = parser.parse_args()
    result = prepare(args.packages, args.output) if args.prepare else check(args.packages, args.output)
    print(json.dumps(dict(status=result['status'], hardware_access=False, cases=result.get('cases'))))
