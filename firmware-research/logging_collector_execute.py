"""One fixed logger activation with physical reconnect and explicit close role."""
import argparse
from hashlib import sha256
import json

import logging_collector_install as install
import native_autofota_install as prior

base = prior.isolated('waited_cached_radio_install.py', '_logging_collector_physical_execution')
host = base.host
host.fixed = install.host
host.PRIVATE = install.PRIVATE / 'execution'
host.PLAN = host.PRIVATE / 'plan.json'
require = host.require


def plan_data():
    install.host.preparation()
    checks = install.PRIVATE / 'physical-execution-checks.txt'
    text = checks.read_text().replace('\r\n', '\n')
    require('Ran 7 tests' in text and '\nOK\n' in text and 'FAILED' not in text,
            'Matching fixed-pair physical handoff checks required')
    proof = json.loads(host.PIN_PROOF.read_text())
    require(proof['pin_off_persisted'] and proof['startup_classification']['kind'] == 'SINGLE_MAIN_START',
            'Qualified independent PIN-off normal startup required')
    delivery = install.PRIVATE / 'upload-result.json'
    record = json.loads(delivery.read_text())
    require(record['status'] == 'NEW_MATCHED_PACKAGES_BLE_DELIVERED_VERIFIED_NOT_STAGED'
            and record['final_login_level'] == 0 and len(record['before_blocks']) == 128,
            'Complete current-support upload and public cleanup required')
    expected = {n: raw for mode in install.SPECS
                for n, raw in install.host.adapter().bundle(mode, signed=True)['files'].items()}
    require(len(record['delivery']['files']) == 4, 'Both complete signed packages required')
    for row in record['delivery']['files']:
        require(row['name'] in expected and row['verified'] and row['closed']
                and row['bytes'] == len(expected[row['name']])
                and row['sha256'] == sha256(expected[row['name']]).hexdigest(), 'Uploaded package differs')
    names = set(install.host.seal_data()['sources']) | set(host.physical.SOURCES) | {
        'cached_radio_install.py', 'test_cached_radio_install.py', 'waited_cached_radio_install.py',
        'logging_collector_execute.py', 'test_logging_collector_execute.py'}
    proofs = (install.host.PLAN, install.workers.PLAN, delivery, checks, host.PIN_PROOF)
    return dict(sources={n: sha256((host.ROOT / n).read_bytes()).hexdigest() for n in names},
                proofs={p.relative_to(host.ROOT.parent).as_posix(): sha256(p.read_bytes()).hexdigest() for p in proofs},
                scope='Exact current logging-support to fixed logger controller and exact restore; full source/readback, startup and public-role close witnesses. No collector settings, acquisition, network, PIN or movement command.')


def preparation():
    require(json.loads(host.PLAN.read_text()) == plan_data(), 'Logging execution source/evidence changed')


host.preparation = preparation


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--prepare', action='store_true')
    group.add_argument('--execute', choices=tuple(install.SPECS))
    args = parser.parse_args(argv)
    if args.prepare:
        data = plan_data()
        host.PRIVATE.mkdir(exist_ok=False)
        with host.PLAN.open('x') as stream:
            json.dump(data, stream, indent=2)
        print('FIXED_LOGGING_COLLECTOR_PHYSICAL_OBSERVER_PREPARED')
        return 0
    return host.main(['--execute', args.execute] if args.execute else [])


if __name__ == '__main__':
    raise SystemExit(main())
