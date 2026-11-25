"""One changed autonomous-connection experiment after the verified TLS-byte fix.

Reuse the fixed temporary TLS program and exact cleanup. The installed helper
must be96456a, independently read back and retired by the physical observer.
No new firmware is sent here. The reference file is historical stationary data;
raw LAN Service authentication is not production TLS/HMAC or field acceptance.
"""
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace

import native_autofota_install as prior
import logging_tls_execute as installed
import prepare_logging_owner_tls as fix

scope = prior.isolated('logging_tls_trial.py', '_corrected_tls_autonomous_connection')
scope.PRIVATE = installed.install.PRIVATE / 'connection-tls-off'
scope.PLAN = scope.PRIVATE / 'plan.json'
scope.workers = SimpleNamespace(ROOT=fix.ROOT, patch=fix, before=installed.install.workers.before)
CHECKS = installed.install.PRIVATE / 'connection-checks.txt'


def witness():
    installed.preparation()
    claim = json.loads((installed.host.PRIVATE / 'diagnostic-driver-attempt.json').read_bytes())
    run = Path(claim['run']).resolve(strict=True)
    scope.require(run.parent == installed.host.PRIVATE.resolve(), 'Own exact correction activation required')
    selected = run / 'result.json'
    result = json.loads(selected.read_bytes())
    reviewed = False
    if result['status'] == 'STOPPED_MATCHED_WIRELESS_WORKER_KEEP_POWER_NO_RETRY':
        import logging_tls_review as review
        accepted = review.accepted()
        scope.require(accepted['original_result_sha256'] == sha256(selected.read_bytes()).hexdigest()
                and accepted['current_image_sha256'] == installed.install.DIAG_SHA,
                'Only the exact accepted separate review may supplement the failed driver')
        selected = review.h.REVIEW
        result = json.loads(selected.read_bytes())
        reviewed = result['status'] == 'CAUSAL_C1_TARGET_VERIFIED_OWN_STAGE_RETIRED'
    scope.require((reviewed or (result['status'] == 'SIGNED_WORKER_TARGET_WIRELESSLY_VERIFIED_OWN_STAGE_RETIRED'
            and result['full_image_verified_by_block_fingerprints'])) and result['stage_retirement_acknowledged']
            and result['final_login_level'] == result['last_closed_login_level'] == '00',
            'Successful fresh image/startup/owned retirement and public close required')
    target = fix.build(fix.original())
    installed.host.qualified.verifier.check_blocks(result['after_blocks'], target)
    return selected


def plan_data():
    accepted = witness()
    checks = CHECKS.read_text().replace('\r\n', '\n')
    scope.require('Ran 2 tests' in checks and '\nOK\n' in checks and 'FAILED' not in checks, 'Fixed adapter checks required')
    sources = set(scope.SOURCES) | {'logging_tls_connection.py', 'test_logging_tls_connection.py',
                                   'prepare_logging_owner_tls.py', 'logging_tls_review.py',
                                   'test_logging_tls_review.py', 'startup_baseline_reconcile.py',
                                   'test_startup_baseline_reconcile.py'}
    return dict(scope=__doc__, image_sha256=sha256(fix.build(fix.original())).hexdigest(),
        sources={n: sha256((fix.ROOT / n).read_bytes()).hexdigest() for n in sources},
        accepted_install_sha256=sha256(accepted.read_bytes()).hexdigest(),
        checks_sha256=sha256(CHECKS.read_bytes()).hexdigest(),
        network=scope.connection.NETWORK, peer=scope.connection.PEER,
        profile_sha256={mode: sha256(raw).hexdigest() for mode, raw in scope.PROGRAMS.items()},
        reference=scope.connection.reference(), secure_transport_qualified=False)


scope.plan_data = plan_data


def main(argv=None):
    import sys
    args = sys.argv[1:] if argv is None else argv
    if args == ['--prepare']:
        data = plan_data()
        scope.PRIVATE.mkdir(exist_ok=False)
        with scope.PLAN.open('x') as out:
            json.dump(data, out, indent=2)
        print('CORRECTED_TLS_CONNECTION_TRIAL_PREPARED')
        return 0
    return scope.main(args)


if __name__ == '__main__':
    raise SystemExit(main())
