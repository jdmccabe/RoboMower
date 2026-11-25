"""Qualified fresh-link startup and immutable receipt for the TLS-byte fix."""
import argparse
from hashlib import sha256
import json

import native_autofota_install as prior
import logging_tls_install as install
import logging_tls_delivery_finish as delivery

bound = prior.isolated('logging_owner_execute.py', '_tls_byte_physical_execution')
bound.install = install
install.bound.save = install.bound.bound.save = bound.save
host = bound.host
host.fixed = install.host
host.PRIVATE = install.PRIVATE / 'execution'
host.PLAN = host.PRIVATE / 'plan.json'


def admit_delivery(record):
    host.require(record.get('status') == 'EXACT_SIGNED_PAIR_NATIVE_HASH_VERIFIED_NOT_STAGED'
        and record.get('all_four_native_hashes_verified') is True
        and record.get('public_logout_verified') is True and record.get('close_verified') is True,
        'Fresh complete native-hash delivery and public cleanup required')
    rows = record.get('files', [])
    host.require(len(rows) == 4 and {row.get('name') for row in rows} == set(delivery.FILES),
        'All four exact signed source names required')
    for row in rows:
        raw = delivery.FILES[row['name']]
        host.require(row.get('bytes') == len(raw) and row.get('sha256') == sha256(raw).hexdigest()
            and row.get('verification') == 'fresh_native_file_sha256', 'Exact native signed-source hashes required')
    host.qualified.verifier.check_blocks(record.get('blocks', []), install.workers.before.read_bytes())


def plan_data():
    install.preparation()
    delivery.preparation()
    accepted = delivery.PRIVATE / 'result.json'
    admit_delivery(json.loads(accepted.read_bytes()))
    checks = install.PRIVATE / 'physical-execution-checks.txt'
    admission = install.PRIVATE / 'delivery-admission-checks.txt'
    for file, count in ((checks, 15), (admission, 2)):
        text = file.read_text().replace('\r\n', '\n')
        host.require(f'Ran {count} tests' in text and '\nOK\n' in text and 'FAILED' not in text,
            'Current lifecycle and native-source admission checks required')
    proof = json.loads(host.PIN_PROOF.read_bytes())
    host.require(proof['pin_off_persisted'] and proof['startup_classification']['kind'] == 'SINGLE_MAIN_START',
        'Qualified PIN-off normal startup required')
    names = set(install.host.seal_data()['sources']) | set(host.physical.SOURCES) | {
        'cached_radio_install.py', 'test_cached_radio_install.py', 'waited_cached_radio_install.py',
        'logging_owner_execute.py', 'test_logging_owner_execute.py', 'immutable_install_result.py',
        'test_immutable_install_result.py', 'logging_collector_restart.py', 'test_logging_collector_restart.py',
        'logging_tls_execute.py', 'test_logging_tls_execute.py', 'test_logging_tls_delivery_admission.py',
        'logging_tls_delivery_finish.py', 'test_logging_tls_delivery_finish.py'}
    proofs = (install.PLAN, install.workers.PLAN, delivery.PLAN, accepted, checks, admission, host.PIN_PROOF)
    data = dict(sources={n: sha256((host.ROOT / n).read_bytes()).hexdigest() for n in names},
        proofs={p.relative_to(host.ROOT.parent).as_posix(): sha256(p.read_bytes()).hexdigest() for p in proofs})
    data['scope'] = ('Exact0cf514 to96456a two TLS-byte corrections and exact0cf514 rollback. '
        'Unchanged source readback, power/state/driver, physical reconnect/startup and owned retirement gates. '
        'Delivery uses fresh native hashes of the retained signed sources, plus complete missing-signature readback; '
        'the installer still independently reads the complete selected package before staging. '
        'No PIN, motion, collector setting, endpoint or network command. Original upload failure stays unchanged.')
    return data


bound.plan_data = plan_data
host.preparation = bound.preparation


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--prepare', action='store_true')
    group.add_argument('--execute', choices=tuple(install.SPECS))
    args = parser.parse_args(argv)
    if args.prepare:
        data = plan_data()
        host.PRIVATE.mkdir(exist_ok=False)
        with host.PLAN.open('x') as out:
            json.dump(data, out, indent=2)
        print('TLS_BYTE_FIXED_PHYSICAL_EXECUTION_PREPARED')
        return 0
    return host.main(['--execute', args.execute] if args.execute else [])


def __getattr__(name):
    return getattr(bound, name)


if __name__ == '__main__':
    raise SystemExit(main())
