"""Explicit recovery from the exact unaccepted C1 startup; offline by default.

Reuses the existing owned-invalidation and baseline-restore transaction. It
does not accept C1, replay its activation, or admit another diagnostic image.
"""
import argparse
import json
from types import SimpleNamespace

import native_autofota_install as install
import paused_wifi_config_review as startup_review
from fixed_package_readback import verify_files
from service_auth_progress import session_with_progress

recovery = install.isolated('fota_flag_baseline_recovery.py', '_native_autofota_explicit_recovery')
recovery.install = install
recovery.filtered = SimpleNamespace(adapter=install.adapter, prepared=install.preparation,
                                   PLAN=install.PLAN, standby=startup_review)
recovery.PRIVATE = install.PRIVATE/'explicit-baseline-recovery'
recovery.PLAN = recovery.PRIVATE/'plan.json'
recovery.PROOF = recovery.PRIVATE/'checks.txt'
recovery.FAILED = install.PRIVATE/'diagnostic-20261115T045242124885Z'
recovery.FAILED_SHA = 'e607c180ad9d60387d1a8196462268d10b569a3a421920e1f6c91c25a689de72'
recovery.READ = install.PRIVATE/'public-current-20261115T050401115048Z.json'
recovery.READ_SHA = '61f98124931aa1c3a69016d647c6c03fed124f08d595919c443d564ea94a91b4'
PROBE = install.ROOT/'private/native-autofota-connection-20261114/service-version-20261115T054828353374Z/result.json'
recovery.SOURCES = ('native_autofota_recovery.py', 'test_native_autofota_recovery.py',
                    'service_auth_progress.py', 'test_service_auth_progress.py',
                    'fota_flag_baseline_recovery.py', 'test_fota_flag_baseline_recovery.py',
                    'fixed_package_readback.py')
require, sha = install.require, install.sha
OWNER_SCREEN_VERIFIED = False


def reviewed_failure():
    install.preparation()
    require(sha((recovery.FAILED/'result.json').read_bytes()) == recovery.FAILED_SHA
            and sha(recovery.READ.read_bytes()) == recovery.READ_SHA,
            'Preserve the exact failed activation and independent C1 image read')
    record = json.loads((recovery.FAILED/'result.json').read_text())
    runner = install.adapter()
    attempt = json.loads(runner.claim('diagnostic').read_text())
    diagnostic, restore = runner.bundle('diagnostic', signed=True), runner.bundle('restore', signed=True)
    require(install.ROOT.parent in recovery.FAILED.resolve().parents
            and recovery.Path(attempt['run']).resolve() == recovery.FAILED.resolve()
            and record['status'] == 'STOPPED_MATCHED_WIRELESS_WORKER_KEEP_POWER_NO_RETRY'
            and record['error'] == 'RuntimeError: Unexplained startup; no automatic recovery'
            and record['expected_before_sha256'] == install.BASE_SHA
            and record['expected_after_sha256'] == install.DIAG_SHA
            and record['staged_payload_name'] == diagnostic['name']
            and record['staged_payload_sha256'] == sha(diagnostic['payload'])
            and record['stage_acknowledged'] is True and record['stage_rpc_result'] == 0
            and record['stage_reply_bytes'] == 0 and record['restart_frame_transmitted'] is True
            and record['outgoing_rpc_counts'].get('4842/1') == 1
            and record['outgoing_rpc_counts'].get('4562/0') == 1
            and not record['outgoing_rpc_counts'].get('4842/2')
            and not record.get('stage_retirement_acknowledged')
            and not (recovery.FAILED/'stage-retirement-attempt.json').exists()
            and not runner.claim('restore').exists(), 'Only the owned, unretired C1 failure is admitted')
    require(not startup_review.accepted(startup_review.classify(recovery.FAILED, record)),
            'Recovery must not accept the C1 startup')
    kernel = runner.make_kernel({})
    kernel.verifier.check_blocks(record['before_blocks'], diagnostic['before'])
    independent = json.loads(recovery.READ.read_text())
    require(independent['status'] == 'READ_ONLY_CURRENT_IMAGE_CAPTURED_STARTUP_STILL_UNACCEPTED'
            and independent['original_diagnostic_accepted'] is False
            and independent['authentication'] is False and independent['installer_touched'] is False,
            'Independent C1 read must remain read-only and unaccepted')
    kernel.verifier.check_blocks(independent['blocks'], restore['before'])
    probe = json.loads(PROBE.read_text())
    transaction = probe['transaction']
    require(probe['status'] == 'SERVICE_VERSION_PROBE_FAILED_CLEAN'
            and transaction['status'] == 'SERVICE_WIFI_CONNECTION_FAILED_CLEAN'
            and transaction.get('error') == 'TimeoutError: '
            and transaction['redirect_claimed'] is False and transaction['check_claimed'] is False
            and transaction['endpoint_restored'] is True and transaction['logout_verified'] is True
            and not transaction['cleanup_errors'] and not probe['cleanup_errors']
            and probe['operator_pin_requests_sent'] == probe['firmware_actions'] == probe['motion_requests'] == 0,
            'Preserved connection failure must precede redirect/check and verify public logout')
    kernel.verifier.check_blocks(probe['firewall_preflight_blocks'], restore['before'])
    kernel.verifier.check_blocks(transaction['before_blocks'], restore['before'])
    require(restore['before_sha'] == install.DIAG_SHA and restore['after_sha'] == install.BASE_SHA,
            'Only exact C1 to accepted baseline recovery is admitted')
    return restore


recovery.reviewed_failure = reviewed_failure
old_plan = recovery.plan_data


def plan_data():
    result = old_plan()
    result.update(status='C1_UNACCEPTED_STARTUP_EXPLICIT_BASELINE_RECOVERY_OFFLINE',
                  probe_result_sha256=sha(PROBE.read_bytes()),
                  owner_screen_normal_no_new_error=False,
                  owner_screen_report='Screen off; no buttons or wake attempted.',
                  execution_requires_fresh_owner_screen_report=True,
                  signed_source_read_chunk_bytes=512,
                  authentication_progress='Only operation, byte counts, timestamps, exception type and remaining Service attempts; no credential bytes.')
    return result


recovery.plan_data = plan_data
old_new_record = recovery.new_record


def new_record(phase):
    require(OWNER_SCREEN_VERIFIED, 'Fresh normal-screen/no-new-error report required for recovery')
    return old_new_record(phase)


recovery.new_record = new_record
old_kernel_for = recovery.kernel_for


def kernel_for(record):
    kernel = old_kernel_for(record)
    execute = kernel.execute

    async def traced_execute(run, spec, current):
        kernel.PassiveSession = session_with_progress(kernel.PassiveSession, current,
                                                     lambda: kernel.save(run/'result.json', current))
        return await execute(run, spec, current)

    kernel.execute = traced_execute
    return kernel


recovery.kernel_for = kernel_for
old_invalidate = recovery.invalidate


async def invalidate(run, record, kernel, spec):
    persist = lambda: kernel.save(run/'result.json', record)
    kernel.PassiveSession = session_with_progress(kernel.PassiveSession, record, persist)
    recovery.verify_files = lambda session, files, current: verify_files(session, files, current, persist)
    return await old_invalidate(run, record, kernel, spec)


recovery.invalidate = invalidate


def main(argv=None):
    global OWNER_SCREEN_VERIFIED
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--prepare', action='store_true')
    action.add_argument('--execute', choices=('invalidate', 'restore'))
    parser.add_argument('--owner-screen-normal', action='store_true')
    args = parser.parse_args(argv)
    if args.prepare:
        text = recovery.PROOF.read_text().replace('\r\n', '\n')
        require('Ran 16 tests' in text and '\nOK\n' in text and 'FAILED' not in text,
                'Matching C1 recovery/progress checks required')
        recovery.durable(recovery.PLAN, plan_data())
        print('OFFLINE_C1_BASELINE_RECOVERY_SEALED_NOT_EXECUTED')
    elif args.execute:
        require(args.owner_screen_normal, 'Fresh normal-screen/no-new-error report required for recovery')
        OWNER_SCREEN_VERIFIED = True
        return recovery.run_phase(args.execute)
    else:
        reviewed_failure()
        print('OFFLINE_C1_BASELINE_RECOVERY_NO_HARDWARE')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
