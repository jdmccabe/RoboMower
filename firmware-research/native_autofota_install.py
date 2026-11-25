"""Fixed native-AutoFota-getter diagnostic/restore admission; offline by default.

Uses the qualified Paused/Stopped installer, filtered log reads and bounded
signed-source readback. No arbitrary image, PIN, motion or automatic retry.
"""
import json
from types import SimpleNamespace

import paused_wifi_service_install as frozen
import native_autofota_workers as workers
import paused_wifi_config_review as startup_review
from capture_mow_start import FastLogSession
from fixed_package_readback import verify_files
from fota_flag_delivery_after_cleanup import template as observed_delivery, adapted_file_job

ROOT, PRIVATE, BASE_SHA = frozen.ROOT, workers.PRIVATE, frozen.BASE_SHA
PLAN, PLAN_DIGEST = PRIVATE/'installation-plan-v2.json', PRIVATE/'installation-plan-v2.sha256'
DIAG_SHA = 'c1a76b6e7f8c55b7542b2eb9c99e6808c2b27d9ccf7ae1db09c223c88fbd94bc'
SPECS = {
    'diagnostic': ('cxu-f5e7c0843826a73f.bin', '89c01920abd0ef82d11ce7a42f7b2400cbd3b9fa4502c2ce30612ece5caed6a6', BASE_SHA, DIAG_SHA),
    'restore': ('cxu-fc6d965737359c87.bin', '9816d3946af63899a8a8ec39f1a244345a8d2505ae589ea25054e1ccb4196abb', DIAG_SHA, BASE_SHA),
}
QUALIFICATIONS = tuple(frozen.QUALIFICATIONS)+('docs/verification/native-autofota-workers-2026-11-14.json',)
EXTRA_SOURCES = tuple(frozen.EXTRA_SOURCES)+(
    'native_autofota_workers.py', 'test_native_autofota_workers.py',
    'prepare_native_autofota_guard.py', 'test_native_autofota_guard.py',
    'native_autofota_install.py', 'test_native_autofota_install.py',
    'fixed_package_readback.py', 'test_fixed_package_readback.py',
    'fota_flag_delivery_after_cleanup.py', 'test_fota_flag_delivery_after_cleanup.py',
    'paused_wifi_config_review.py', 'test_paused_wifi_config_review.py',
    'paused_wifi_standby_postcheck.py', 'test_paused_wifi_standby_postcheck.py',
    'capture_mow_start.py', 'test_mow_log_capture.py')
legacy, sha, require, isolated = frozen.legacy, frozen.sha, frozen.require, frozen.isolated
APP_PRIVATE, PYTHON = frozen.APP_PRIVATE, frozen.PYTHON
ReadOnlyJobs, NativeOperationGate = frozen.ReadOnlyJobs, frozen.NativeOperationGate
HOST_TESTS = 19


def template():
    module = isolated('paused_wifi_service_install.py', '_native_autofota_fixed_host')
    for name in ('PRIVATE', 'PLAN', 'PLAN_DIGEST', 'BASE_SHA', 'DIAG_SHA', 'SPECS',
                 'QUALIFICATIONS', 'EXTRA_SOURCES', 'APP_PRIVATE', 'PYTHON',
                 'ReadOnlyJobs', 'NativeOperationGate'):
        setattr(module, name, globals()[name])
    module.preparation = preparation
    return module


def adapter():
    runner = template().adapter()
    runner.delivery = SimpleNamespace(template=observed_delivery)
    runner.file_job, _ = adapted_file_job()
    previous = runner.make_kernel

    def make_kernel(record):
        kernel = previous(record)
        kernel.config_cycle = SimpleNamespace(classify=startup_review.classify, accepted=startup_review.accepted)

        class FilteredStartup(kernel.startup.StartupSession):
            list_files, read_file = FastLogSession.list_files, FastLogSession.read_file

        class FilteredPassive(kernel.PassiveSession):
            list_files, read_file = FastLogSession.list_files, FastLogSession.read_file

        kernel.startup.StartupSession, kernel.PassiveSession = FilteredStartup, FilteredPassive
        execute = kernel.execute

        async def fixed_execute(run, spec, current):
            kernel.verify_files = lambda session, files, state: verify_files(
                session, files, state, lambda: kernel.save(run/'result.json', state))
            return await execute(run, spec, current)

        kernel.execute = fixed_execute
        return kernel

    runner.make_kernel = make_kernel
    return runner


def seal_data():
    require(json.loads(workers.PLAN.read_text()) == workers.qualification(), 'Exact worker/loader/recovery qualification changed')
    result = template().seal_data()
    proof = PRIVATE/'host-checks-v3.txt'
    text = proof.read_text().replace('\r\n', '\n')
    require(f'Ran {HOST_TESTS} tests' in text and '\nOK\n' in text and 'FAILED' not in text,
            'Matching fixed host admission tests required')
    reader_proof = ROOT/'private/fota-flag-snapshot-20261114/baseline-recovery-20261114/paced-read-restore/checks.txt'
    reader = reader_proof.read_text().replace('\r\n', '\n')
    require('Ran 7 tests' in reader and '\nOK\n' in reader and 'FAILED' not in reader, 'Bounded reader tests missing')
    receipt = json.loads((ROOT.parent/'docs/verification/fota-paced-readback-admission-2026-11-14.json').read_text())
    for name in ('fixed_package_readback.py', 'test_fixed_package_readback.py'):
        require(receipt['source_sha256']['firmware-research/'+name] == sha((ROOT/name).read_bytes()),
                'Bounded reader proof source changed')
    result.update(status='NATIVE_AUTO_FOTA_FIXED_HOST_OFFLINE_SEALED',
                  worker_qualification_sha256=sha(workers.PLAN.read_bytes()),
                  host_checks_sha256=sha(proof.read_bytes()), bounded_reader_checks_sha256=sha(reader_proof.read_bytes()),
                  filtered_baseline_and_startup_logs=True, source_read_chunk_bytes=512,
                  delivery_budget_seconds=600, actual_write_ack_trace=True,
                  adapted_file_job_sha256=adapted_file_job()[1],
                  scope='Only exact0ec-to-c1 diagnostic and exact restore. No connection request in this installer; source signatures, image, power, state, driver, startup and retirement gates retained.')
    return result


def preparation():
    raw = PLAN.read_bytes()
    require(sha(raw) == PLAN_DIGEST.read_text().strip(), 'Host plan digest differs')
    require(json.loads(raw) == json.loads(json.dumps(seal_data())), 'Fixed host source/proof seal changed')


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
