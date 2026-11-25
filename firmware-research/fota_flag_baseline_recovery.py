"""Explicit rollback of the exact startup-unaccepted four-byte diagnostic.

This does not accept that diagnostic or replay its stage/restart. A new recovery
claim first invalidates its owned installer, with fresh current-image/source
verification. Only an acknowledged, fully checked invalidation can admit one
exact baseline restore through the unchanged qualified worker pipeline.
"""
import argparse
import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import struct
import sys
import threading

import fota_flag_filtered_install as filtered
from ble_service_read import service_key
from owner_inert_stage import verify_files

install = filtered.install
require, sha = install.require, install.sha
PRIVATE = install.PRIVATE/'baseline-recovery-20261114'
PLAN = PRIVATE/'recovery-plan.json'
FAILED = install.PRIVATE/'diagnostic-20261114T191326874764Z'
FAILED_SHA = 'd09009ea38c763a19ea5e5ea3939a59e8532f81abc4f5c4f2405ba1ec90a6ac3'
READ = install.PRIVATE/'independent-four-byte-read/result.json'
READ_SHA = '753c100f74c3afb95a1422f6e9ae24cc0993b44ec0ed7ec79587d7ae2aaca276'
SOURCES = ('fota_flag_baseline_recovery.py', 'test_fota_flag_baseline_recovery.py')
PROOF = PRIVATE/'host-checks.txt'


def durable(path, value):
    install.frozen.frozen.durable_claim(path, value)


def reviewed_failure():
    filtered.prepared()
    raw = (FAILED/'result.json').read_bytes()
    require(sha(raw) == FAILED_SHA and sha(READ.read_bytes()) == READ_SHA,
            'Preserve the exact failed activation and independent image read')
    record = json.loads(raw)
    runner = install.adapter()
    attempt = json.loads(runner.claim('diagnostic').read_text())
    diagnostic = runner.bundle('diagnostic', signed=True)
    restore = runner.bundle('restore', signed=True)
    require(Path(attempt['run']).resolve() == FAILED.resolve()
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
            and not (FAILED/'stage-retirement-attempt.json').exists()
            and not runner.claim('restore').exists(), 'Only this owned, unretired diagnostic failure is admitted')
    require(not filtered.standby.accepted(filtered.standby.classify(FAILED, record)),
            'This is recovery from an unaccepted startup, never diagnostic acceptance')
    kernel = runner.make_kernel({})
    kernel.verifier.check_blocks(record['before_blocks'], diagnostic['before'])
    independent = json.loads(READ.read_text())
    require(independent['status'] == 'FOUR_NATIVE_FOTA_CACHE_VALIDITY_RESULTS_CAPTURED',
            'The independent read is not the expected complete diagnostic capture')
    for name in ('before_blocks', 'after_blocks'):
        kernel.verifier.check_blocks(independent[name], restore['before'])
    require(restore['before_sha'] == install.DIAG_SHA and restore['after_sha'] == install.BASE_SHA,
            'Exact current diagnostic to accepted baseline direction required')
    return restore


def plan_data():
    spec = reviewed_failure()
    return dict(status='EXPLICIT_UNACCEPTED_DIAGNOSTIC_BASELINE_RECOVERY_OFFLINE',
                failed_result_sha256=FAILED_SHA, independent_read_sha256=READ_SHA,
                filtered_install_plan_sha256=sha(filtered.PLAN.read_bytes()),
                source_sha256={name: sha((install.ROOT/name).read_bytes()) for name in SOURCES},
                proof_sha256=sha(PROOF.read_bytes()),
                before_sha256=spec['before_sha'], after_sha256=spec['after_sha'],
                payload_name=spec['name'], payload_sha256=sha(spec['payload']),
                minimum_battery_percent=25, original_diagnostic_accepted=False,
                owner_screen_normal_no_new_error=True, owner_powered_and_stopped=True,
                scope='One owned installer invalidation for recovery, then one separately claimed exact baseline restore. No retry, PIN, motion, map/settings write or acceptance of the failed diagnostic.')


def prepared():
    require(json.loads(PLAN.read_text()) == plan_data(), 'Recovery source or witness seal changed')


def restore_claim(mode, probe_mode='detached'):
    require(mode == 'restore' and probe_mode == 'detached', 'Only detached exact baseline recovery is admitted')
    return PRIVATE/'restore-attempt.json'


def kernel_for(record):
    kernel = filtered.adapter().make_kernel(record)
    kernel.PRIVATE, kernel.claim = PRIVATE, restore_claim
    original = kernel.preimage

    def preimage(current, spec):
        prepared()
        require(spec['mode'] == 'restore' and spec['before_sha'] == install.DIAG_SHA
                and spec['after_sha'] == install.BASE_SHA, 'Recovery cannot install a diagnostic or another image')
        if current.get('phase') == 'restore':
            path = PRIVATE/'invalidation-result.json'
            require(current.get('invalidation_result_sha256') == sha(path.read_bytes()),
                    'Recovery invalidation receipt changed before staging')
            after_clear_admitted(json.loads(path.read_text()))
        original(current, spec)

    kernel.preimage = preimage
    return kernel


def new_record(phase):
    spec = reviewed_failure()
    return dict(status='EXPLICIT_BASELINE_RECOVERY_PREPARED', phase=phase, mode='restore',
                no_active_debugger=True, probe_mode='detached', recovery_pico_present=False,
                usb_pico_absent=True, pico_signal_leads_detached=True,
                owner_safe_space_confirmed=True, new_geometry_confirmed=True,
                owner_screen_normal_no_new_error=True, motor_isolation=False,
                operator_pin_requests_sent=0, restart_transmission_begun=False,
                expected_before_sha256=spec['before_sha'], expected_after_sha256=spec['after_sha'],
                original_diagnostic_accepted=False, failed_result_sha256=FAILED_SHA,
                recovery_plan_sha256=sha(PLAN.read_bytes()))


def after_clear_admitted(record):
    spec = reviewed_failure()
    require(record['status'] == 'OWNED_FAILED_INSTALLER_INVALIDATED_CURRENT_IMAGE_UNCHANGED'
            and record['original_diagnostic_accepted'] is False
            and record['failed_result_sha256'] == FAILED_SHA
            and record['recovery_plan_sha256'] == sha(PLAN.read_bytes())
            and record['invalidation_acknowledged'] is True
            and record['invalidation_rpc_result'] == 0 and record['invalidation_reply_bytes'] == 0
            and record['final_login_level'] == '00'
            and record['outgoing_rpc_counts'].get('4842/2') == 1
            and not record['outgoing_rpc_counts'].get('4842/1')
            and not record['outgoing_rpc_counts'].get('4562/0')
            and not record.get('restart_transmission_begun')
            and not record.get('logout_error'), 'Complete one-shot invalidation, logout and unchanged-image evidence required')
    kernel = kernel_for({})
    for name in ('before_blocks', 'after_clear_blocks'):
        kernel.verifier.check_blocks(record[name], spec['before'])
    return spec


def invalidation_session(parent, record, persist):
    # Restrict this phase's session at the wire boundary as well as by control
    # flow. The operator/PIN path is disabled by the inherited session guard.
    class InvalidationOnly(parent):
        def prepare_request(self, packet):
            if packet[8] == 1 and len(packet) >= 20 and packet[10] == 0:
                operation = struct.unpack_from('<HH', packet, 12)
                require(operation not in ((4842, 1), (4562, 0)), 'No stage or restart in invalidation phase')
                if operation == (4842, 2):
                    require(record.get('invalidation_armed') is True
                            and not record.get('invalidation_frame_prepared'), 'Invalidation is unarmed or may already have been sent')
                    record['invalidation_frame_prepared'] = True
                    persist()
            return super().prepare_request(packet)

    return InvalidationOnly


async def invalidate(run, record, kernel, spec):
    persist = lambda: kernel.save(run/'result.json', record)
    kernel.PassiveSession = invalidation_session(kernel.PassiveSession, record, persist)
    device = await kernel.BleakScanner.find_device_by_address(kernel.ADDRESS, timeout=8)
    require(device is not None, 'Mower unavailable for explicit recovery')
    async with kernel.BleakClient(device, timeout=12, pair=False,
                                 winrt={'use_cached_services': False, 'address_type': 'public'}) as client:
        session = await kernel.linked(client, spec, record)
        primary = None
        try:
            await kernel.fingerprint_image(session, spec['before'], record, 'before_blocks', persist)
            record['service_authentication_started'] = True
            persist()
            await session.authenticate_service(service_key(install.ROOT/'private/tif-decompiled/TifBase.Robotics.MowerInterface.G4/Security.cs'))
            require(await session.service(4664, 0) == b'\2', 'One owned Service login required')
            await verify_files(session, spec['files'], record)
            await kernel.preflight(session, record)
            await kernel.fresh_status(session, record)
            kernel.preimage(record, spec)  # Original image, identity, signatures, power/state and ownership gates.
            durable(run/'invalidation-attempt.json', dict(rpc='4842/2', failed_result_sha256=FAILED_SHA,
                    scope='One invalidation for explicit recovery; original diagnostic remains unaccepted'))
            record['invalidation_armed'] = True
            persist()
            result, body = await session.clear_once()
            record.update(invalidation_rpc_result=result, invalidation_reply_bytes=len(body))
            persist()
            require(result == 0 and not body, 'Invalidation not acknowledged; no restore or replay')
            record['invalidation_acknowledged'] = True
            persist()
        except BaseException as error:
            primary = error
            raise
        finally:
            try:
                level = await session.service(4664, 0)
                require(level in (b'\0', b'\2'), 'Unexpected cleanup role')
                if level == b'\2':
                    require(record.get('service_authentication_started'), 'Unowned Service login')
                    await session.service(4664, 15)
                require(await session.service(4664, 0) == b'\0', 'Public logout unverified')
                record['final_login_level'] = '00'
            except Exception as error:
                record['logout_error'] = type(error).__name__+': '+str(error)
                if primary is None:
                    raise
            finally:
                await kernel.startup.close(client, session, record)
                persist()
    # New public connection, no additional service login or mutation. Complete
    # current-image proof is mandatory before the separate restore admission.
    async with kernel.BleakClient(device, timeout=12, pair=False,
                                 winrt={'use_cached_services': False, 'address_type': 'public'}) as client:
        session = await kernel.linked(client, spec, record)
        try:
            await kernel.fingerprint_image(session, spec['before'], record, 'after_clear_blocks', persist)
            require(await session.service(4664, 0) == b'\0', 'Public session required after invalidation')
        finally:
            await kernel.startup.close(client, session, record)
            persist()
    record['status'] = 'OWNED_FAILED_INSTALLER_INVALIDATED_CURRENT_IMAGE_UNCHANGED'
    after_clear_admitted(record)
    persist()


def run_phase(phase):
    prepared()
    require(Path(sys.executable).resolve() == install.PYTHON.resolve(), 'Fixed BLE interpreter required')
    with install.NativeOperationGate(threading.Lock(), install.ReadOnlyJobs(install.APP_PRIVATE/'observations.sqlite3'),
                                     install.APP_PRIVATE/'native-activity.lock'):
        prepared()
        record = new_record(phase)
        kernel = kernel_for(record)
        kernel.no_debugger()
        kernel.startup.pico_absent()
        spec = reviewed_failure()
        if phase == 'restore':
            cleared = PRIVATE/'invalidation-result.json'
            spec = after_clear_admitted(json.loads(cleared.read_text()))
            record['invalidation_result_sha256'] = sha(cleared.read_bytes())
        claim = PRIVATE/(phase+'-driver-attempt.json')
        run = PRIVATE/(phase+'-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
        durable(claim, dict(run=str(run), plan_sha256=sha(PLAN.read_bytes()), scope='One explicit recovery phase; no replay'))
        run.mkdir()
        snapshot = run/'source-snapshot'
        snapshot.mkdir()
        for name in SOURCES:
            shutil.copy2(install.ROOT/name, snapshot/name)
        kernel.save(run/'result.json', record)
        print('RUN_DIRECTORY='+str(run), flush=True)
        try:
            if phase == 'invalidate':
                asyncio.run(invalidate(run, record, kernel, spec))
                durable(PRIVATE/'invalidation-result.json', record)
                code = 0
            else:
                # Deliberate recovery admission above replaces only the normal
                # "accepted diagnostic" prerequisite. All actual before/stage/
                # startup/after/retirement gates execute unchanged in kernel.
                code = asyncio.run(kernel.execute(run, spec, record))
        except Exception as error:
            record.update(status='EXPLICIT_RECOVERY_STOPPED_KEEP_POWER_NO_RETRY', error=type(error).__name__+': '+str(error))
            kernel.save(run/'result.json', record)
            code = 1
        print(record['status'], flush=True)
        return code


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--prepare', action='store_true')
    action.add_argument('--execute', choices=('invalidate', 'restore'))
    parser.add_argument('--owner-screen-normal', action='store_true')
    args = parser.parse_args(argv)
    if args.prepare:
        require(args.owner_screen_normal, 'The owner must report normal screen response and no new error')
        raw = PROOF.read_bytes()
        text = raw.decode().replace('\r\n', '\n')
        require('Ran 10 tests' in text and '\nOK\n' in text and 'FAILED' not in text, 'Ten matching recovery host checks required')
        durable(PLAN, plan_data())
        print('OFFLINE_EXPLICIT_BASELINE_RECOVERY_SEALED_NOT_EXECUTED')
    elif args.execute:
        return run_phase(args.execute)
    else:
        reviewed_failure()
        print('OFFLINE_EXPLICIT_BASELINE_RECOVERY_NO_HARDWARE')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
