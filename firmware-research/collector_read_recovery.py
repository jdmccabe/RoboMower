"""Prepare and fault-test matching sector-5/23 recovery offline only.

No init, real adapter/target configuration, key, radio or device access exists
in this CLI. The generated controller is never invoked against a mower here.
"""
import argparse
import hashlib
import itertools
import json
from pathlib import Path
import re
import subprocess

import prepare_collector_diagnostics as patch
import prepare_collector_read_workers as package

ROOT = patch.ROOT
DIRECTORY = package.OUTPUT.parent / 'recovery'


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def controller():
    original = (ROOT / 'verified_worker_recovery.tcl').read_text()
    text = package.replace_once(original, '{0 0x40000 0x60000 0x180000}',
                                '{0 0x20000 0x40000 0x1A0000}')
    if text.count('{6 0x40000 23 0x1E0000}') != 2:
        raise ValueError('Original recovery geometry anchors differ')
    text = text.replace('{6 0x40000 23 0x1E0000}', '{5 0x20000 23 0x1E0000}')
    return text.replace('6/23', '5/23')


def mock_prefix():
    original = (ROOT / 'test_440iq_first_write.tcl').read_text()
    stop = original.index('set fw_artifacts ')
    text = original[:stop]
    text = package.replace_once(text, 'in {6 23}', 'in {5 23}')
    text = text.replace('sector==6', 'sector==5').replace('(06|23)', '(05|23)')
    text = package.replace_once(text, '$number eq "06" ? 6 : 23', '$number eq "05" ? 5 : 23')
    text = package.replace_once(text, '$offset==0x40000', '$offset==0x20000')
    text = package.replace_once(text, '$address==0x08040000', '$address==0x08020000')
    text = package.replace_once(text, 'set number 06;', 'set number 05;')
    return re.sub(r'\bs6\b', 's5', text)


def fault_test():
    original = (ROOT / 'test_verified_worker_recovery.tcl').read_text()
    anchor = 'source [find verified_worker_recovery.tcl]\n'
    if original.count(anchor) != 1:
        raise ValueError('Recovery fixture source anchor differs')
    text = ('source [find collector-read-recovery-mock.tcl]\n'
            'source [find collector-read-recovery.tcl]\n' + original.split(anchor, 1)[1])
    text = text.replace('sector==6', 'sector==5').replace('(06|23)', '(05|23)')
    text = package.replace_once(text, '$number eq "06" ? 6 : 23', '$number eq "05" ? 5 : 23')
    text = package.replace_once(text, '$offset==0x40000', '$offset==0x20000')
    text = package.replace_once(text, '{134479872 136183808}', '{134348800 136183808}')
    text = package.replace_once(text, 'set number 06;', 'set number 05;')
    text = package.replace_once(text, '$erases eq "6" && $writes eq "6"', '$erases eq "5" && $writes eq "5"')
    return re.sub(r'\bs6\b', 's5', text)


def prepare():
    if DIRECTORY.exists():
        raise FileExistsError('Preserve previous recovery preparation')
    baseline = patch.BASELINE.read_bytes()
    target = patch.build(baseline)
    DIRECTORY.mkdir()
    (DIRECTORY / 'baseline-full.bin').write_bytes(baseline)
    for sector, offset in package.SECTORS:
        (DIRECTORY / f'baseline-sector-{sector:02d}.bin').write_bytes(baseline[offset:offset + 0x20000])
    (DIRECTORY / 'collector-read-recovery.tcl').write_text(controller())
    (DIRECTORY / 'collector-read-recovery-mock.tcl').write_text(mock_prefix())
    (DIRECTORY / 'collector-read-recovery-test.tcl').write_text(fault_test())
    fixtures = DIRECTORY / 'fixtures'
    fixtures.mkdir()
    for first, second in itertools.product(('original', 'candidate', 'erased'), repeat=2):
        image = bytearray(baseline)
        for state, offset in ((first, 0x20000), (second, 0x1E0000)):
            image[offset:offset + 0x20000] = (b'\xff' * 0x20000 if state == 'erased'
                                            else (baseline if state == 'original' else target)[offset:offset + 0x20000])
        (fixtures / f'{first}-{second}.bin').write_bytes(image)
    bad = bytearray(baseline)
    bad[0x40000] ^= 1
    (fixtures / 'outside-bad.bin').write_bytes(bad)
    (fixtures / 'bad-sector.bin').write_bytes(bytes(0x20000))
    metadata = {'status': 'RECOVERY_ARTIFACTS_PREPARED_NOT_EXECUTED', 'baseline_sha256': patch.BASE_SHA,
                'sources': {name: digest((ROOT / name).read_bytes()) for name in
                            ('collector_read_recovery.py', 'prepare_collector_read_workers.py',
                             'verified_worker_recovery.tcl', 'test_verified_worker_recovery.tcl',
                             'test_440iq_first_write.tcl', '440iq_owner_auth.tcl', '440iq_first_write_test.tcl')},
                'generated': {p.name: digest(p.read_bytes()) for p in DIRECTORY.iterdir() if p.is_file()},
                'hardware_actions': 'NONE; offline artifacts only. Explicit failed-trial admission and physical recovery are separate.'}
    (DIRECTORY / 'preparation.json').write_text(json.dumps(metadata, indent=2) + '\n')
    return metadata


def check():
    # Imported only for the pinned executable path. No probe inventory or init.
    import wireless_verifier_host as verifier
    metadata = json.loads((DIRECTORY / 'preparation.json').read_text())
    for name, expected in metadata['sources'].items():
        if digest((ROOT / name).read_bytes()) != expected:
            raise ValueError('Recovery source changed: ' + name)
    for name, expected in metadata['generated'].items():
        if digest((DIRECTORY / name).read_bytes()) != expected:
            raise ValueError('Recovery artifact changed: ' + name)
    if any((DIRECTORY / name).exists() for name in ('result.json', 'openocd.log', 'candidate')):
        raise FileExistsError('No recovery-fixture replay')
    command = [str(verifier.probe.EXE), '-s', str(DIRECTORY), '-s', str(ROOT),
               '-c', 'noinit', '-c', 'set recovery_test_root ' + verifier.probe.tcl_path(DIRECTORY)
               + '; set recovery_artifacts ' + verifier.probe.tcl_path(DIRECTORY),
               '-f', str(DIRECTORY / 'collector-read-recovery-test.tcl')]
    native = subprocess.run(command, cwd=ROOT, capture_output=True, timeout=60)
    raw = native.stdout + native.stderr
    (DIRECTORY / 'openocd.log').write_bytes(raw)
    text = raw.decode(errors='replace')
    count = text.count('OFFLINE_RAM_RECOVERY_PASS ')
    passed = native.returncode == 0 and count == 15 and 'OFFLINE_RAM_RECOVERY_TESTS_PASSED_15' in text
    record = {'status': 'NEW_5_23_RECOVERY_15_OFFLINE_CASES_PASSED' if passed else 'NEW_RECOVERY_OFFLINE_FAILED',
              'cases': count, 'native_exit_code': native.returncode, 'hardware_access': False,
              'baseline_sha256': patch.BASE_SHA, 'log_sha256': digest(raw),
              'preparation_sha256': digest((DIRECTORY / 'preparation.json').read_bytes())}
    (DIRECTORY / 'result.json').write_text(json.dumps(record, indent=2) + '\n')
    if not passed:
        print(text[-2400:])
    return record


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prepare', action='store_true')
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    if args.prepare == args.check:
        raise SystemExit('Choose one offline step: --prepare or --check')
    result = prepare() if args.prepare else check()
    print(json.dumps({'status': result['status'], 'directory': str(DIRECTORY),
                      'cases': result.get('cases'), 'hardware_access': False}))
    if args.check and result['native_exit_code'] != 0:
        raise SystemExit(1)
