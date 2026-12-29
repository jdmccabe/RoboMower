"""Offline qualification and existing owner signing for the fixed pull pair."""
import argparse
import json
import os
import subprocess
import sys
from uuid import uuid4
import pull_logger_package as package

ROOT, PRIVATE, PAIR = package.ROOT, package.PRIVATE, package.PAIR
assets = package.assets
RELEASE = PRIVATE / 'release.json'
tests = {'test_native_log_reconnect': 34, 'test_pull_worker': 11, 'test_pull_timing': 3,
         'test_pull_host': 15}
workflow = package.isolated('survey_logger_release')
workflow.package = package
workflow.PRIVATE, workflow.PAIR, workflow.RELEASE = PRIVATE, PAIR, RELEASE
workflow.SOURCES += ('pull_logger_package.py', 'pull_logger_host.py', 'pull_logger_release.py',
                     'test_pull_host.py', 'test_pull_timing.py', 'test_pull_worker.py',
                     'test_pull_staging.py', 'test_native_log_reconnect.py', 'test_native_log_client.py',
                     'test_native_log_reconnect_host.py', 'test_native_delivery_staging.py',
                     'test_http_native.py', 'test_http_native_workers.py',
                     '../app/server/collector_http.py', '../app/server/collector_plan.py')
signed_bundle, bundle = workflow.signed_bundle, workflow.bundle


def proof(module, count, filename):
    path = PRIVATE / filename
    env = dict(os.environ, RML_NATIVE_PAIR=str(PAIR), RML_NATIVE_BUILD=str(package.BUILD))
    if module == 'test_pull_staging':
        env['NATIVE_DELIVERY_SIGNED_CHECK'] = '1'
    result = subprocess.run([sys.executable, '-m', 'unittest', module], cwd=ROOT, env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    with path.open('xb') as stream:
        stream.write(result.stdout)
    if result.returncode:
        raise RuntimeError(result.stdout.decode(errors='replace')[-1200:])
    text = path.read_text().replace('\r', '')
    package.require(f'Ran {count} tests in ' in text and text.endswith('\nOK\n')
                    and 'skipped=' not in text and 'FAILED' not in text, 'Failed proof ' + module)
    return package.digest(path)


def sources():
    return {name: package.digest(ROOT / name) for name in workflow.SOURCES}


def seal():
    package.require(not RELEASE.exists(), 'Preserve sealed release')
    for mode in ('diagnostic', 'restore'):
        assets(mode)
    before = sources()
    proofs = {}
    directory = 'proofs-' + uuid4().hex
    (PRIVATE / directory).mkdir()
    for module, count in tests.items():
        name = directory + '/' + module + '.txt'
        proofs[name] = proof(module, count, name)
        print(module, 'passed', flush=True)
    package.require(before == sources(), 'Sources changed during qualification')
    with RELEASE.open('x') as stream:
        json.dump(dict(status='PULL_LOGGER_OFFLINE_SEALED', hardware_contacted=False, installed=False,
                       sources=before, pair_sha256=package.digest(PAIR/'manifest.json'), proofs=proofs),
                  stream, indent=2)
    workflow.verify_release()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('seal', 'sign', 'stage', 'check'))
    action = parser.parse_args().action
    if action == 'seal':
        seal()
    elif action == 'sign':
        workflow.sign()
    elif action == 'stage':
        proof('test_pull_staging', 4, 'staging-tests.txt')
    if action in ('stage', 'check'):
        for mode in ('diagnostic', 'restore'):
            bundle(mode)
    print('PULL_LOGGER_' + action.upper() + '_OFFLINE')
