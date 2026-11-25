"""Fixed four-byte read diagnostic and exact restore; offline by default.

Reuses the Paused/Stopped installer with new images, seals and one-shot claims.
No arbitrary firmware, operator PIN, connection request or motion is admitted.
"""
import json
from types import SimpleNamespace

import paused_wifi_service_install as frozen
import prepare_fota_flag_snapshot as patch
import paused_wifi_config_review as startup_review

ROOT, PRIVATE, BASE_SHA = frozen.ROOT, patch.PRIVATE, frozen.BASE_SHA
PLAN, PLAN_DIGEST = PRIVATE/'installation-plan.json', PRIVATE/'installation-plan.sha256'
DIAG_SHA = '7b8ebf201b09e1e3952cf368f54c08f05e2567cbb2449765db6a68d459bc7f68'
SPECS = {
    'diagnostic': ('cxu-5f8677056d2eedfa.bin', '5c81cf8ff60009f571ce4feffb6a3bddad23418fe6b396fa58779bb9c11213ec', BASE_SHA, DIAG_SHA),
    'restore': ('cxu-d2a17942e9e0c532.bin', '9816d3946af63899a8a8ec39f1a244345a8d2505ae589ea25054e1ccb4196abb', DIAG_SHA, BASE_SHA),
}
QUALIFICATIONS = frozen.QUALIFICATIONS
EXTRA_SOURCES = tuple(frozen.EXTRA_SOURCES)+(
    'prepare_fota_flag_snapshot.py', 'prepare_fota_flag_workers.py', 'fota_flag_recovery.py',
    'test_fota_flag_snapshot.py', 'test_fota_flag_workers.py', 'fota_flag_snapshot_install.py',
    'test_fota_flag_snapshot_install.py', 'read_fota_flags.py', 'test_read_fota_flags.py',
    'paused_wifi_config_review.py', 'test_paused_wifi_config_review.py',
    'paused_wifi_standby_postcheck.py', 'test_paused_wifi_standby_postcheck.py',
    'stock_wifi_service_connection.py', 'prepare_wireless_verifier.py')
legacy, sha, require, isolated = frozen.legacy, frozen.sha, frozen.require, frozen.isolated
APP_PRIVATE, PYTHON = frozen.APP_PRIVATE, frozen.PYTHON
ReadOnlyJobs, NativeOperationGate = frozen.ReadOnlyJobs, frozen.NativeOperationGate


def template():
    module = isolated('paused_wifi_service_install.py', '_fota_flag_fixed_pair')
    for name in ('PRIVATE', 'PLAN', 'PLAN_DIGEST', 'BASE_SHA', 'DIAG_SHA', 'SPECS',
                 'QUALIFICATIONS', 'EXTRA_SOURCES', 'APP_PRIVATE', 'PYTHON',
                 'ReadOnlyJobs', 'NativeOperationGate'):
        setattr(module, name, globals()[name])
    module.preparation = preparation
    return module


def adapter():
    runner = template().adapter()
    previous = runner.make_kernel

    def make_kernel(record):
        kernel = previous(record)
        kernel.config_cycle = SimpleNamespace(classify=startup_review.classify,
                                              accepted=startup_review.accepted)
        return kernel

    runner.make_kernel = make_kernel
    return runner


def seal_data():
    result = template().seal_data()
    proofs = {}
    for name, count in (('native-reader-checks.txt', 6), ('worker-loader-checks.txt', 11),
                        ('host-checks.txt', 16), ('reader-host-checks.txt', 5)):
        raw = (PRIVATE/name).read_bytes()
        text = raw.decode().replace('\r\n', '\n')
        require(f'Ran {count} tests' in text and '\nOK\n' in text and 'FAILED' not in text,
                'Matching passing diagnostic checks required: '+name)
        proofs[name] = sha(raw)
    recovery = PRIVATE/'recovery'
    evidence = json.loads((recovery/'result.json').read_text())
    require(evidence['status'] == 'NEW_5_23_RECOVERY_15_OFFLINE_CASES_PASSED'
            and evidence['cases'] == 15 and evidence['native_exit_code'] == 0
            and evidence['hardware_access'] is False
            and evidence['log_sha256'] == sha((recovery/'openocd.log').read_bytes())
            and evidence['preparation_sha256'] == sha((recovery/'preparation.json').read_bytes()),
            'Matching simulated recovery proof required')
    preparation_record = json.loads((recovery/'preparation.json').read_text())
    for name, expected in preparation_record['sources'].items():
        require(sha((ROOT/name).read_bytes()) == expected, 'Recovery source differs: '+name)
    for name, expected in preparation_record['generated'].items():
        require(sha((recovery/name).read_bytes()) == expected, 'Recovery fixture differs: '+name)
    require(preparation_record['candidate_sha256'] == DIAG_SHA, 'Recovery candidate differs')
    for name in ('packages/manifest.json', 'recovery/result.json', 'recovery/preparation.json', 'recovery/openocd.log'):
        proofs[name] = sha((PRIVATE/name).read_bytes())
    result.update(status='FIXED_FOUR_FOTA_BYTE_READ_PAIR_OFFLINE_SEALED', new_proofs=proofs,
                  service_read_arguments=[{'module':600, 'offset':i, 'width':1} for i in patch.OFFSETS],
                  scope='One exact four-byte native settings diagnostic and exact restore. Native validity failures remain failures. No settings write, FOTA check or motion.',
                  limits='Offline qualification only. No cold power-loss recovery or new physical capability is established by this seal.')
    return result


def preparation():
    raw = PLAN.read_bytes()
    require(sha(raw) == PLAN_DIGEST.read_text().strip(), 'Installation plan digest differs')
    require(json.loads(raw) == json.loads(json.dumps(seal_data())), 'Diagnostic source/proof seal differs')


def live(action, mode):
    module = template()
    module.adapter = adapter
    return module.live(action, mode)


def main(argv=None):
    module = template()
    module.adapter, module.seal_data, module.live = adapter, seal_data, live
    return module.main(argv)


if __name__ == '__main__':
    raise SystemExit(main())
