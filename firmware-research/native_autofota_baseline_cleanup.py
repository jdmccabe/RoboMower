"""Invalidate only our completed restore marker, without accepting its startup.

The baseline is independently byte-verified. This cleanup never stages,
restarts, writes firmware or accepts the unexplained extra Main start.
"""
import argparse
import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import struct
import threading

import native_autofota_recovery as prior
from service_auth_progress import session_with_progress

install, require, sha = prior.install, prior.require, prior.sha
FAILED = prior.recovery.PRIVATE/'restore-20261115T060832273126Z'
FAILED_SHA = '8d81b728fdb4e6f4fb86a2376f7f371b58cb66b96f17c5811025e05cbbd07625'
READ = install.APP_PRIVATE/'firmware-preflight/captures/firmware_preflight-20261115T061545073696Z.json'
READ_SHA = '01cbb3544900aa01de518b1bd3b0cb5660b357b5db8372b4ac38001aa3acb4bc'
PRIVATE = prior.recovery.PRIVATE/'baseline-marker-cleanup'
PLAN, CLAIM = PRIVATE/'plan.json', PRIVATE/'attempt.json'
SOURCES = ('native_autofota_baseline_cleanup.py', 'test_native_autofota_baseline_cleanup.py',
           'service_auth_progress.py', 'native_autofota_recovery.py', 'fota_flag_baseline_recovery.py')


def reviewed():
    prior.recovery.prepared()
    require(sha((FAILED/'result.json').read_bytes()) == FAILED_SHA and sha(READ.read_bytes()) == READ_SHA,
            'Preserved restore and independent baseline read required')
    result = json.loads((FAILED/'result.json').read_text())
    for name in ('restore-driver-attempt.json', 'restore-attempt.json'):
        claim = json.loads((prior.recovery.PRIVATE/name).read_text())
        require(Path(claim['run']).resolve() == FAILED.resolve(), 'Owned restore claim differs')
    spec = install.adapter().bundle('restore', signed=True)
    require(result['status'] == 'STOPPED_MATCHED_WIRELESS_WORKER_KEEP_POWER_NO_RETRY'
            and result['error'] == 'RuntimeError: Unexplained startup; no automatic recovery'
            and result['startup_classification']['kind'] == 'UNEXPLAINED_STARTUP_SEQUENCE'
            and result['operator_pin_requests_sent'] == 0 and result['stage_acknowledged'] is True
            and result['stage_rpc_result'] == 0 and result['stage_reply_bytes'] == 0
            and result['restart_frame_transmitted'] is True
            and result['staged_payload_name'] == spec['name']
            and result['staged_payload_sha256'] == sha(spec['payload'])
            and result['outgoing_rpc_counts'].get('4842/1') == result['outgoing_rpc_counts'].get('4562/0') == 1
            and not result['outgoing_rpc_counts'].get('4842/2')
            and not result.get('stage_retirement_acknowledged')
            and not (FAILED/'stage-retirement-attempt.json').exists(), 'Only our unretired restore is admitted')
    kernel = install.adapter().make_kernel({})
    kernel.verifier.check_blocks(result['before_blocks'], spec['before'])
    require(not prior.startup_review.accepted(prior.startup_review.classify(FAILED, result)),
            'Cleanup cannot relabel the unexplained startup')
    read = json.loads(READ.read_text())
    require(read['status'] == 'FIRMWARE_PREFLIGHT_CAPTURED' and read['identity_verified'] is True,
            'Independent public capture required')
    kernel.verifier.check_blocks(read['blocks'], spec['target'])
    require(spec['after_sha'] == install.BASE_SHA, 'Only the exact baseline is admitted')
    return spec


def plan_data():
    reviewed()
    proof = PRIVATE/'checks.txt'
    return dict(failed_result_sha256=FAILED_SHA, independent_read_sha256=READ_SHA,
                prior_recovery_plan_sha256=sha(prior.recovery.PLAN.read_bytes()),
                source_sha256={name: sha((install.ROOT/name).read_bytes()) for name in SOURCES},
                checks_sha256=sha(proof.read_bytes()), image_sha256=install.BASE_SHA,
                startup_accepted=False,
                scope='One owned restore-marker invalidation for recovery, two complete baseline image checks and public logout. No firmware, stage, restart, PIN, motion or acceptance.')


def prepared():
    require(json.loads(PLAN.read_text()) == plan_data(), 'Cleanup source/witness seal differs')


def admit_power(record):
    latest = record.get('live_queries', [{}, {}, {}])[2].get('value', 0)
    measured = datetime.fromisoformat(record['power_measurement_utc'])
    age = (datetime.now(timezone.utc)-measured).total_seconds()
    require(record.get('battery_percent', 0) >= 25 and latest >= 25 and 0 <= age <= 30,
            'Fresh battery at or above25% required')


def cleanup_session(parent, record, persist):
    from capture_firmware_preflight import definitions
    reads = {(tuple(row['operation']), b'') for row in definitions()['methods']}
    reads.update((op, b'') for op in ((96, 0), (4698, 10), (4674, 2),
                                    (4664, 15), (4664, 22), (4842, 2)))
    reads.update(((5826, 1), b'\1\1\0cxu-fw-sha256-'+f'{offset:06x}'.encode()+b'\0')
                 for offset in range(0, 0x200000, 0x4000))
    guarded = prior.recovery.invalidation_session(parent, record, persist)

    class CleanupOnly(guarded):
        def prepare_request(self, packet):
            if packet[8] == 1:
                require(len(packet) >= 20 and packet[10] == 0, 'One fixed cleanup RPC required')
                op, data = struct.unpack_from('<HH', packet, 12), packet[18:-2]
                auth = (op == (4664, 10) and data == b'\2' or op == (4664, 11) and len(data) == 256)
                require((op, data) in reads or auth, 'Outside read/auth/owned-clear cleanup scope')
                count = record.get('cleanup_rpc_count', 0)+1
                require(count <= 450, 'Cleanup RPC budget exceeded')
                record['cleanup_rpc_count'] = count
            else:
                require(packet[10:11] in (b'\x14', b'\x08', b'\x02'), 'Only link setup/close permitted')
            return super().prepare_request(packet)

    return session_with_progress(CleanupOnly, record, persist)


async def cleanup(run, record, kernel, spec):
    persist = lambda: kernel.save(run/'result.json', record)
    kernel.PassiveSession = cleanup_session(kernel.PassiveSession, record, persist)
    device = await kernel.BleakScanner.find_device_by_address(kernel.ADDRESS, timeout=8)
    require(device is not None, 'Mower unavailable for cleanup')
    async with kernel.BleakClient(device, timeout=12, pair=False,
                                 winrt={'use_cached_services': False, 'address_type': 'public'}) as client:
        session = await kernel.linked(client, spec, record)
        primary = None
        try:
            await kernel.fingerprint_image(session, spec['target'], record, 'before_blocks', persist)
            await session.authenticate_service(prior.recovery.service_key(install.ROOT/'private/tif-decompiled/TifBase.Robotics.MowerInterface.G4/Security.cs'))
            require(await session.service(4664, 0) == b'\2', 'Owned Service session required')
            await kernel.preflight(session, record)
            await kernel.fresh_status(session, record)
            prepared()
            admit_power(record)
            prior.recovery.durable(run/'invalidation-attempt.json', dict(failed_restore_sha256=FAILED_SHA,
                                   purpose='Recovery cleanup only; startup remains unaccepted'))
            record['invalidation_armed'] = True
            persist()
            result, body = await session.clear_once()
            record.update(invalidation_rpc_result=result, invalidation_reply_bytes=len(body))
            require(result == 0 and not body, 'Cleanup acknowledgement missing; never replay')
            record['invalidation_acknowledged'] = True
        except BaseException as error:
            primary = error
            raise
        finally:
            try:
                try:
                    level = await session.service(4664, 0)
                    require(level in (b'\0', b'\2'), 'Unexpected cleanup authorization')
                    if level == b'\2':
                        await session.service(4664, 15)
                    require(await session.service(4664, 0) == b'\0', 'Public logout not verified')
                    record['final_login_level'] = '00'
                except Exception as error:
                    record['logout_error'] = type(error).__name__
                    if primary is None:
                        raise
                if primary is None:
                    await kernel.fingerprint_image(session, spec['target'], record, 'after_blocks', persist)
                    await kernel.fresh_status(session, record)
            finally:
                await kernel.startup.close(client, session, record)
                persist()
    require(record.get('invalidation_acknowledged') is True and record.get('final_login_level') == '00'
            and not record.get('logout_error') and not record.get('connection_cleanup'), 'Cleanup incomplete')
    for name in ('before_blocks', 'after_blocks'):
        kernel.verifier.check_blocks(record[name], spec['target'])
    record['status'] = 'BASELINE_PRESERVED_OWN_RESTORE_INVALIDATED_FOR_RECOVERY_STARTUP_UNACCEPTED'
    persist()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--prepare', action='store_true')
    action.add_argument('--execute', action='store_true')
    parser.add_argument('--owner-screen-normal', action='store_true')
    args = parser.parse_args(argv)
    if args.prepare:
        text = (PRIVATE/'checks.txt').read_text().replace('\r\n', '\n')
        require('Ran 6 tests' in text and '\nOK\n' in text and 'FAILED' not in text,
                'Matching cleanup checks required')
        prior.recovery.durable(PLAN, plan_data())
        print('OFFLINE_BASELINE_MARKER_CLEANUP_PREPARED')
    elif args.execute:
        require(args.owner_screen_normal, 'Fresh responsive-screen/no-new-error report required')
        prepared()
        require(Path(prior.recovery.sys.executable).resolve() == install.PYTHON.resolve(), 'Fixed BLE interpreter required')
        with install.NativeOperationGate(threading.Lock(), install.ReadOnlyJobs(install.APP_PRIVATE/'observations.sqlite3'),
                                         install.APP_PRIVATE/'native-activity.lock'):
            prepared()
            spec = reviewed()
            run = PRIVATE/('cleanup-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
            prior.recovery.durable(CLAIM, dict(run=str(run), plan_sha256=sha(PLAN.read_bytes()), purpose='One owned cleanup; never replay'))
            run.mkdir()
            record = dict(status='OWN_RESTORE_CLEANUP_PENDING', startup_accepted=False,
                          owner_screen_normal_no_new_error=True, operator_pin_requests_sent=0,
                          no_active_debugger=True, probe_mode='detached', recovery_pico_present=False,
                          usb_pico_absent=True, pico_signal_leads_detached=True,
                          owner_safe_space_confirmed=True, new_geometry_confirmed=True)
            kernel = install.adapter().make_kernel(record)
            kernel.no_debugger()
            kernel.startup.pico_absent()
            kernel.save(run/'result.json', record)
            print('RUN_DIRECTORY='+str(run), flush=True)
            try:
                asyncio.run(cleanup(run, record, kernel, spec))
                code = 0
            except Exception as error:
                record.update(status='OWN_RESTORE_CLEANUP_STOPPED_NO_RETRY', error=type(error).__name__+': '+str(error))
                kernel.save(run/'result.json', record)
                code = 1
            print(record['status'], flush=True)
            return code
    else:
        reviewed()
        print('OFFLINE_BASELINE_MARKER_CLEANUP_NO_HARDWARE')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
