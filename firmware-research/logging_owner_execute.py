"""One fixed native-network-owner install with bounded startup observation.

Only the verified transient zero battery read may settle. All original image,
power, driver, startup, source-readback and owned-stage retirement gates remain.
Terminal driver receipts cannot be overwritten by later adapter cleanup.
"""
import argparse
from hashlib import sha256
import inspect
import json

import logging_owner_install as install
import logging_owner_delivery as delivery_host
import logging_collector_restart as readiness
import native_autofota_install as prior
from immutable_install_result import save

base = prior.isolated('waited_cached_radio_install.py', '_logging_owner_physical_execution')
host = base.host
host.fixed = install.host
host.PRIVATE = install.PRIVATE / 'execution'
host.PLAN = host.PRIVATE / 'plan.json'
base.save = host.save = save
install.bound.save = save
require = host.require
original_isolated = host.isolated


def isolated(name, alias):
    module = original_isolated(name, alias)
    if name == 'physical_restart_control.py':
        source = inspect.getsource(module.observe_once)
        anchor = "record['fresh_transport_before']=await read.status_snapshot(prelude)"
        require(source.count(anchor) == 1, 'Exact public startup readiness anchor required')
        source = source.replace(anchor,
            "record['fresh_transport_before']=await wait_startup_snapshot(prelude,record,persist,snapshot=read.status_snapshot)")
        module.wait_startup_snapshot = readiness.wait_startup_snapshot
        module.observer.save = module.trace.save = save
        exec(compile(source, __file__ + ':bounded_public_readiness', 'exec'), module.__dict__)
    return module


host.isolated = isolated
original_adapter = host.adapter


def adapter(run, record):
    runner, kernel = original_adapter(run, record)
    kernel.save = save
    return runner, kernel


host.adapter = adapter


def plan_data():
    install.host.preparation()
    checks = install.PRIVATE / 'physical-execution-checks.txt'
    text = checks.read_text().replace('\r\n', '\n')
    require('Ran 15 tests' in text and '\nOK\n' in text and 'FAILED' not in text,
            'Matching physical handoff, bounded readiness and immutable receipt checks required')
    proof = json.loads(host.PIN_PROOF.read_text())
    require(proof['pin_off_persisted'] and proof['startup_classification']['kind'] == 'SINGLE_MAIN_START',
            'Qualified independent PIN-off normal startup required')
    delivery_host.preparation()
    delivery = delivery_host.PRIVATE / 'upload-result.json'
    record = json.loads(delivery.read_text())
    require(record['status'] == 'NEW_MATCHED_PACKAGES_BLE_DELIVERED_VERIFIED_NOT_STAGED'
            and record['final_login_level'] == 0 and len(record['before_blocks']) == 128,
            'Complete current-image upload and public cleanup required')
    expected = {n: raw for mode in install.SPECS
                for n, raw in install.host.adapter().bundle(mode, signed=True)['files'].items()}
    require(len(record['delivery']['files']) == 4, 'Both complete signed packages required')
    for row in record['delivery']['files']:
        require(row['name'] in expected and row['verified'] and row['closed']
                and row['bytes'] == len(expected[row['name']])
                and row['sha256'] == sha256(expected[row['name']]).hexdigest(), 'Uploaded package differs')
    names = set(install.host.seal_data()['sources']) | set(host.physical.SOURCES) | {
        'cached_radio_install.py', 'test_cached_radio_install.py', 'waited_cached_radio_install.py',
        'logging_owner_execute.py', 'test_logging_owner_execute.py',
        'immutable_install_result.py', 'test_immutable_install_result.py',
        'logging_collector_restart.py', 'test_logging_collector_restart.py'}
    names |= set(delivery_host.SOURCES)
    proofs = (install.host.PLAN, install.workers.PLAN, delivery_host.PLAN, delivery, checks, host.PIN_PROOF)
    return dict(sources={n: sha256((host.ROOT / n).read_bytes()).hexdigest() for n in names},
                proofs={p.relative_to(host.ROOT.parent).as_posix(): sha256(p.read_bytes()).hexdigest() for p in proofs},
                scope='Exact27ceaa to native owner/E30 helper and exact rollback. Full readback, bounded public readiness, strict startup and public close; immutable terminal results. No settings, movement, PIN or recovery replay.')


def preparation():
    require(json.loads(host.PLAN.read_bytes()) == plan_data(), 'Native owner execution source/evidence changed')


host.preparation = preparation


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    group = cli.add_mutually_exclusive_group()
    group.add_argument('--prepare', action='store_true')
    group.add_argument('--execute', choices=tuple(install.SPECS))
    args = cli.parse_args(argv)
    if args.prepare:
        data = plan_data()
        host.PRIVATE.mkdir(exist_ok=False)
        with host.PLAN.open('x') as stream:
            json.dump(data, stream, indent=2)
        print('NATIVE_OWNER_PHYSICAL_OBSERVER_PREPARED')
        return 0
    return host.main(['--execute', args.execute] if args.execute else [])


if __name__ == '__main__':
    raise SystemExit(main())
