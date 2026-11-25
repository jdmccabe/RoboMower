"""New fixed owner/cycle candidate and exact27ceaa rollback; offline only."""
from hashlib import sha256
import json
from types import SimpleNamespace

import native_autofota_workers as prior
import prepare_logging_owner as patch

ROOT = patch.ROOT
before = ROOT / 'private/logging-collector-20261119/packages/diagnostic/target-full.bin'
PROOF = ROOT / 'private/logging-network-owner-20261119/owner-native-proof.json'
scope = prior.isolated('native_autofota_workers.py', '_native_logging_owner_pair')
scope.PRIVATE = ROOT / 'private/logging-network-owner-20261119/pair-v2'
scope.OUTPUT, scope.RECOVERY = scope.PRIVATE / 'packages', scope.PRIVATE / 'recovery'
scope.PLAN = scope.PRIVATE / 'offline-qualification.json'
scope.SOURCES = ('logging_owner_workers.py', 'test_logging_owner_workers.py', 'prepare_logging_owner.py',
                 'test_logging_owner.py', 'prepare_logging_cycle.py', 'onboard_logger/native_network_owner.c',
                 'onboard_logger/build_native_network_owner.py')
scope.require(sha256(before.read_bytes()).hexdigest() == patch.BASE_SHA, 'Exact current27ceaa artifact required')
scope.patch = SimpleNamespace(original=SimpleNamespace(BASELINE=before, BASE_SHA=patch.BASE_SHA, ROOT=ROOT),
    build=patch.build, __file__=patch.__file__, LAN_SOURCE=patch.controller.access.c1.LAN_SOURCE)


def builder():
    h = prior.isolated('prepare_stock_wifi_service_workers.py', '_native_owner_fixed_5_23')
    h.patch = scope.patch
    old = h.workers.isolated_builder
    h.workers = SimpleNamespace(**vars(h.workers))

    def adapted():
        worker = old()
        worker.BASE_SHA, worker.BASELINE, worker.diagnostic = patch.BASE_SHA, before, patch.build
        return worker

    h.workers.isolated_builder = adapted
    original = h.build

    def pair(mode):
        raw, meta, preimage, target = original(mode)
        meta.update(payload_filename='cxu-' + scope.sha(b'native-log-owner-v1/' + mode.encode() + raw)[:16] + '.bin',
                    status='UNSIGNED_FIXED_NATIVE_LOG_OWNER_AND_ROLLBACK')
        return raw, meta, preimage, target

    h.build = pair
    return h


def policy_proof():
    proof = json.loads(PROOF.read_bytes())
    checks = PROOF.with_name('owner-native-integrated-checks.txt')
    scope.require(proof['status'] == 'NATIVE_OWNER_10_ARM_CASES_OFFLINE_ONLY'
        and proof['checks_sha256'] == scope.sha(checks.read_bytes())
        and proof['candidate_sha256'] == scope.sha(patch.build(before.read_bytes()))
        and proof['before_sha256'] == patch.BASE_SHA, 'Sealed native owner input/candidate required')
    for name, digest in proof['sources'].items():
        scope.require(scope.sha((ROOT / name).read_bytes()) == digest, 'Native proof source changed: ' + name)
    scope.require(proof['helper_manifest_sha256'] == scope.sha((patch.BUILD / 'manifest.json').read_bytes()),
                  'Compiled helper proof changed')
    return dict(basis=proof['limits'], candidate_sha256=proof['candidate_sha256'],
                proof_sha256=scope.sha(PROOF.read_bytes()), source_sha256=proof['sources'])


scope.builder, scope.policy_reuse = builder, policy_proof
build = lambda mode: builder().build(mode)
scope.build = build
original_recovery_fixture = scope.recovery_fixture


def recovery_fixture():
    fixture = original_recovery_fixture()
    original_test = fixture.fault_test

    def fault_test():
        baseline = before.read_bytes()
        target = patch.build(baseline)
        scope.require(baseline[0x20000:0x40000] == target[0x20000:0x40000],
                      'Candidate/original header aliases require exact byte equality')
        text = original_test()
        anchor = '    global recovery_test_root recovery_artifacts mode s5 s23\n'
        scope.require(text.count(anchor) == 1, 'Exact mock full-read state anchor required')
        # The original fixture uses symbolic sector states. Canonicalize only
        # the proven byte-identical header so its final flag test checks bytes,
        # while erased/partial header cases still require a real repair.
        return text.replace(anchor, anchor + '    if {$s5 eq "candidate"} {set s5 original}\n')

    fixture.fault_test = fault_test
    return fixture


scope.recovery_fixture = recovery_fixture
original_qualification = scope.qualification


def qualification():
    result = original_qualification()
    result.update(status='NATIVE_LOG_OWNER_PAIR_OFFLINE_QUALIFIED_NOT_INSTALLED',
        scope='Exact27ceaa to native connection owner/E30 correction and exact27ceaa restore; fixed sectors5/23.',
        limits='Offline native10, fresh worker/loader and simulated recovery checks only. No stable physical connection, autonomous upload, field recording, cleanup or app outcome is qualified.')
    return result


scope.qualification = qualification


def __getattr__(name):
    return getattr(scope, name)


if __name__ == '__main__':
    raise SystemExit(scope.main())
