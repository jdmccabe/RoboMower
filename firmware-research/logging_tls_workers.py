"""Exact two-byte TLS fix and installed0cf514 rollback; offline by default."""
from hashlib import sha256
import json
from types import SimpleNamespace

import native_autofota_workers as prior
import prepare_logging_owner_tls as fix

bound = prior.isolated('logging_owner_workers.py', '_tls_byte_fixed_worker_pair')
bound.before = fix.previous.scope.OUTPUT / 'diagnostic/target-full.bin'
bound.patch = SimpleNamespace(**vars(fix), controller=fix.previous.patch.controller)
scope = bound.scope
scope.PRIVATE = fix.ROOT / 'private/logging-owner-tls-20261120'
scope.OUTPUT, scope.RECOVERY = scope.PRIVATE / 'packages', scope.PRIVATE / 'recovery'
scope.PLAN = scope.PRIVATE / 'offline-qualification.json'
scope.SOURCES = ('logging_tls_workers.py', 'test_logging_tls_workers.py',
                 'prepare_logging_owner_tls.py', 'test_logging_owner_tls.py')
scope.require(sha256(bound.before.read_bytes()).hexdigest() == fix.BASE_SHA, 'Exact installed owner artifact required')
scope.patch = SimpleNamespace(original=SimpleNamespace(BASELINE=bound.before, BASE_SHA=fix.BASE_SHA, ROOT=fix.ROOT),
    build=fix.build, __file__=fix.__file__, LAN_SOURCE=fix.previous.patch.controller.access.c1.LAN_SOURCE)


def policy_proof():
    # Preserve the original native controller/owner proof and source hashes.
    previous = fix.previous.policy_proof()
    check = fix.ROOT / 'private/logging-socket-snapshot-20261120/owner-tls-checks.txt'
    text = check.read_text().replace('\r\n', '\n')
    scope.require('Ran 4 tests' in text and '\nOK\n' in text and 'FAILED' not in text,
                  'Actual native TLS/external getter and corrected guard checks required')
    live = fix.ROOT.parent / 'docs/verification/native-socket-flag-diagnosis-2026-11-20.json'
    proof = json.loads(live.read_bytes())
    target = fix.build(bound.before.read_bytes())
    scope.require(proof['installed_image_sha256'] == fix.BASE_SHA
            and proof['uninstalled_candidate_sha256'] == sha256(target).hexdigest()
            and proof['narrowed_flags']['external_available']
            and proof['narrowed_flags']['exact_profile_settings_host_tls_restored'],
            'Live wrong-flag diagnosis and cleanup required')
    return dict(basis='Original unchanged native controller/owner policy plus four exact ROM getter/corrected-guard regressions. New worker/loader and recovery qualification are mandatory.',
        candidate_sha256=sha256(target).hexdigest(), before_sha256=fix.BASE_SHA,
        previous_policy=previous, check_sha256=sha256(check.read_bytes()).hexdigest(),
        live_diagnosis_sha256=sha256(live.read_bytes()).hexdigest(),
        source_sha256={n: sha256((fix.ROOT / n).read_bytes()).hexdigest() for n in scope.SOURCES})


scope.policy_reuse = policy_proof
bound.policy_proof = policy_proof
# The existing isolated builder and recovery fixture close over `bound` globals;
# their current-image, exact target, sector geometry and header equality remain.
old_qualification = scope.qualification


def qualification():
    result = old_qualification()
    result.update(status='TLS_BYTE_FIXED_PAIR_OFFLINE_QUALIFIED_NOT_INSTALLED',
        scope='Exact0cf514 to two corrected TLS byte loads and exact0cf514 rollback; all other image bytes and native gates retained.',
        limits='Offline four native regressions, fresh11 worker/loader and15 simulated recovery cases. No live installation, autonomous connection or field acceptance.')
    return result


scope.qualification = qualification


def __getattr__(name):
    return getattr(bound, name)


if __name__ == '__main__':
    raise SystemExit(scope.main())
