"""Offline four-sector OpenOCD fault injection and independent host checks.

Loads no adapter/target config and never calls init. All target/flash operations
are mocked by the Tcl fixture. No USB or mower access is performed.
"""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import first_write_host as proven

BASE = Path(__file__).resolve().parent
ROOT = BASE / 'private/owner-updater-20261024'


def main():
    fixtures = ROOT / 'controller-fixtures'
    fixtures.mkdir(exist_ok=True)
    original = (ROOT / 'auth-artifacts/original-full.bin').read_bytes()
    candidate = (ROOT / 'auth-artifacts/candidate-full.bin').read_bytes()
    bad = bytearray(original); bad[0x100] ^= 1
    prepared = {'outside-bad.bin': bytes(bad), 'short.bin': original[:-1],
                'bad-sector.bin': bytes(0x20000), 'erased-sector.bin': b'\xff' * 0x20000}
    # These are every full-image state reached by the fixed27 scenarios.
    states = [('original',) * 4, ('candidate',) * 4,
              ('erased', 'original', 'original', 'original'),
              ('candidate', 'candidate', 'candidate', 'erased')]
    for state in states:
        image = bytearray(original)
        for phase, offset in zip(state, (0x20000, 0x40000, 0x1A0000, 0x1E0000)):
            image[offset:offset + 0x20000] = (b'\xff' * 0x20000 if phase == 'erased'
                else (original if phase == 'original' else candidate)[offset:offset + 0x20000])
        prepared['-'.join(state) + '.bin'] = bytes(image)
    for name, content in prepared.items():
        path = fixtures / name
        if path.exists():
            if path.read_bytes() != content:
                raise ValueError('Existing offline fixture changed')
        else:
            path.write_bytes(content)
    run = ROOT / ('controller-offline-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    run.mkdir()
    command = [str(proven.EXE), '-s', str(proven.TOOL / 'openocd/scripts'), '-s', str(BASE), '-c',
        f'set owner_test_root {proven.tcl_path(ROOT)}; set owner_run_root {proven.tcl_path(run)}; source [find test_owner_auth_controller.tcl]']
    native = subprocess.run(command, cwd=BASE, capture_output=True, timeout=60)
    log = native.stdout + native.stderr
    (run / 'openocd.log').write_bytes(log)
    text = log.decode(errors='replace')
    count = text.count('OFFLINE_OWNER_AUTH_CONTROLLER_PASS ')
    if native.returncode or count != 27 or 'OFFLINE_OWNER_AUTH_CONTROLLER_TESTS_PASSED_27' not in text:
        print(text)
        raise RuntimeError('Offline controller qualification failed: ' + str(run))
    environment = dict(os.environ, OWNER_AUTH_CONTROLLER_TEST_RUN=str(run))
    host = subprocess.run([sys.executable, '-m', 'unittest', '-v', 'test_owner_auth_host'],
        cwd=BASE, env=environment, capture_output=True, timeout=30)
    host_log = host.stdout + host.stderr
    (run / 'host-tests.txt').write_bytes(host_log)
    record = {'status': 'OFFLINE_CONTROLLER_AND_HOST_PASSED' if host.returncode == 0 else 'HOST_CHECKS_FAILED',
        'controller_cases': count, 'host_return_code': host.returncode,
        'controller_log_sha256': hashlib.sha256(log).hexdigest(),
        'host_log_sha256': hashlib.sha256(host_log).hexdigest(), 'hardware_access': False}
    (run / 'result.json').write_text(json.dumps(record, indent=2))
    print('RUN_DIRECTORY=' + str(run))
    print(json.dumps(record, indent=2))
    if host.returncode:
        print(host_log.decode(errors='replace'))
    return host.returncode


if __name__ == '__main__':
    raise SystemExit(main())
