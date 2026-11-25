"""Matched continuous-logger image and exact read-only-image restore pair."""
import json
from types import SimpleNamespace

import native_autofota_workers as prior
import prepare_logging_collector as patch

ROOT = patch.native.ROOT
before = ROOT / 'private/logging-access-20261119/packages/diagnostic/target-full.bin'
INVENTORY = ROOT / 'private/logging-access-20261119/inventory/result.json'
scope = prior.isolated('native_autofota_workers.py', '_logging_collector_worker_scope')
scope.PRIVATE = ROOT / 'private/logging-collector-20261119'
scope.OUTPUT, scope.RECOVERY = scope.PRIVATE / 'packages', scope.PRIVATE / 'recovery'
scope.PLAN = scope.PRIVATE / 'offline-qualification.json'
scope.SOURCES = ('logging_collector_workers.py', 'test_logging_collector_workers.py',
                 'prepare_logging_collector.py', 'logging_collector_profile.py', 'test_logging_collector.py')


def records():
    result = json.loads(INVENTORY.read_bytes())
    scope.require(result['status'] == 'LOGGING_NATIVE_SETTINGS_BACKEND_AND_RESOURCE_INVENTORY_VERIFIED'
                  and result['public_logout_verified'] and result['close_verified'],
                  'Accepted live collector-settings preimage required')
    values = [bytes.fromhex(row) for row in result['settings_records']]
    scope.require(len(values) == 12 and all(len(row) == 84 for row in values)
                  and not any(v for i, v in enumerate(values[8]) if i not in (1, 2, 3, 83)),
                  'Unused channel-8 fields with preserved native padding required')
    return values


def candidate(image):
    return patch.build(image, records())


scope.require(patch.access.sha(before.read_bytes()) == patch.BASE_SHA,
              'Exact installed logging-read support artifact required')
scope.patch = SimpleNamespace(original=SimpleNamespace(BASELINE=before, BASE_SHA=patch.BASE_SHA, ROOT=ROOT),
    build=candidate, __file__=patch.__file__, LAN_SOURCE=patch.access.c1.LAN_SOURCE)


def builder():
    h = prior.isolated('prepare_stock_wifi_service_workers.py', '_continuous_logging_fixed_pair')
    h.patch = scope.patch
    old = h.workers.isolated_builder
    h.workers = SimpleNamespace(**vars(h.workers))

    def adapted():
        worker = old()
        worker.BASE_SHA, worker.BASELINE, worker.diagnostic = patch.BASE_SHA, before, candidate
        return worker

    h.workers.isolated_builder = adapted
    original = h.build

    def pair(mode):
        raw, meta, preimage, target = original(mode)
        meta.update(payload_filename='cxu-' + patch.access.sha(b'logging-collector-v1/' + mode.encode() + raw)[:16] + '.bin',
                    status='UNSIGNED_CONTINUOUS_LOGGING_FIXED_PAIR')
        return raw, meta, preimage, target

    h.build = pair
    return h


def policy_proof():
    check = scope.PRIVATE.with_name('logging-collector-checks-20261119') / 'native-controller.txt'
    text = check.read_text().replace('\r\n', '\n')
    scope.require('Ran 9 tests' in text and '\nOK\n' in text and 'FAILED' not in text,
                  'Matching native collector/control checks required')
    image = candidate(before.read_bytes())
    return dict(basis='Fresh compiled native parser, autostart, unlimited cycles, fixed cache CAS/rollback and bounded flush receipt checks. No hardware result.',
                candidate_sha256=patch.access.sha(image), before_sha256=patch.BASE_SHA,
                check_sha256=patch.access.sha(check.read_bytes()),
                settings_inventory_sha256=patch.access.sha(INVENTORY.read_bytes()),
                profile_sha256=patch.access.sha(patch.profile.build_config()),
                source_sha256={'firmware-research/' + n: patch.access.sha((ROOT / n).read_bytes()) for n in scope.SOURCES})


scope.builder = builder
scope.policy_reuse = policy_proof
build = lambda mode: builder().build(mode)
scope.build = build
old_qualification = scope.qualification


def qualification():
    result = old_qualification()
    result.update(status='CONTINUOUS_LOGGING_FIXED_PAIR_OFFLINE_QUALIFIED_NOT_INSTALLED',
                  scope='Fixed native logging controller and exact installed read-only-image restore; fresh parser/control, worker/loader and simulated recovery checks.',
                  limits='No recording, firmware installation, retention, mowing, restart persistence or autonomous Wi-Fi delivery is qualified by these offline checks.')
    return result


scope.qualification = qualification


def __getattr__(name):
    return getattr(scope, name)


if __name__ == '__main__':
    raise SystemExit(scope.main())
