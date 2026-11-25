"""Install the fixed read-only snapshot diagnostic, read it, and restore."""
import argparse
import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import struct
from types import SimpleNamespace

import collector_read_trial as prior
import prepare_collector_settings_snapshot as snapshot
import read_collector_management as management
from ble_service_read import service_key


ROOT, PRIVATE = snapshot.ROOT, snapshot.PRIVATE
PLAN = PRIVATE / 'snapshot-trial-plan.json'
DIAG_SHA = '636d8ed4feb05e658f10a61437039d4a97b8a5967a81c9caa9cfcf22ed380958'
SPECS = {
    'diagnostic': ('cxu-619b83f406c8c02e.bin', 'fe6eeb033ace3ea151090fc8eeb4da8fb6263bb8ad5e70c1e2eb82d9e35b43f0',
                   snapshot.original.BASE_SHA, DIAG_SHA),
    'restore': ('cxu-4a22ff393eca81a2.bin', '9816d3946af63899a8a8ec39f1a244345a8d2505ae589ea25054e1ccb4196abb',
                DIAG_SHA, snapshot.original.BASE_SHA),
}
SOURCES = tuple(sorted(set(prior.old.SOURCES) | set(prior.NEW_SOURCES) | {
    'ble_package_delivery.py', 'verified_worker_upload.py', 'prepare_collector_channel8.py',
    'prepare_collector_settings_snapshot.py', 'test_collector_settings_snapshot.py',
    'test_collector_channel_settings.py', 'collector_settings_snapshot_trial.py',
    'test_collector_settings_snapshot_host.py',
}))
require, sha, save = prior.require, prior.sha, prior.save


def recover_offline():
    worker = prior.old.isolated('collector_read_recovery.py', 'settings_snapshot_recovery')
    worker.DIRECTORY = PRIVATE / 'recovery'
    worker.patch = SimpleNamespace(BASELINE=snapshot.original.BASELINE, BASE_SHA=snapshot.original.BASE_SHA,
                                   build=snapshot.build)
    worker.prepare()
    result = worker.check()
    require(result['status'] == 'NEW_5_23_RECOVERY_15_OFFLINE_CASES_PASSED', 'Matching recovery check failed')


def prior_restore():
    prior.preparation()
    public = ROOT.parent / 'docs/verification/native-collector-live-2026-11-05.json'
    run = Path(json.loads(prior.claim('restore').read_text())['run'])
    raw = (run / 'result.json').read_bytes()
    require(sha(raw) == json.loads(public.read_text())['restore']['result_sha256'], 'Prior physical restore witness differs')
    result = json.loads(raw)
    spec = prior.make_kernel(result).owned(run, result)
    require(spec['after_sha'] == snapshot.original.BASE_SHA and result['stage_retirement_acknowledged'] is True
            and result['final_login_level'] == '00' and result['full_image_verified_by_block_fingerprints'] is True,
            'Prior exact baseline restore proof incomplete')
    return sha(raw)


def sealed_data():
    restore_sha = prior_restore()
    proofs = {}
    for name, count in (('native-check-v2.txt', 13), ('snapshot-host-checks.txt', 6)):
        raw = (PRIVATE / name).read_bytes()
        text = raw.decode().replace('\r\n', '\n')
        require(f'Ran {count} tests' in text and '\nOK\n' in text and 'FAILED' not in text, 'Missing passing checks')
        proofs[name] = sha(raw)
    recovery_path = PRIVATE / 'recovery'
    recovery = json.loads((recovery_path / 'result.json').read_text())
    require(recovery['status'] == 'NEW_5_23_RECOVERY_15_OFFLINE_CASES_PASSED' and recovery['cases'] == 15
            and recovery['hardware_access'] is False and recovery['native_exit_code'] == 0
            and recovery['log_sha256'] == sha((recovery_path / 'openocd.log').read_bytes())
            and recovery['preparation_sha256'] == sha((recovery_path / 'preparation.json').read_bytes()),
            'New recovery evidence differs')
    recovery_preparation = json.loads((recovery_path / 'preparation.json').read_text())
    for name, digest in recovery_preparation['sources'].items():
        require(sha((ROOT / name).read_bytes()) == digest, 'Recovery source differs')
    for name, digest in recovery_preparation['generated'].items():
        require(sha((recovery_path / name).read_bytes()) == digest, 'Recovery artifact differs')
    require(sha((recovery_path / 'fixtures/candidate-candidate.bin').read_bytes()) == DIAG_SHA
            and sha((recovery_path / 'baseline-full.bin').read_bytes()) == snapshot.original.BASE_SHA,
            'Recovery was checked against different images')
    for name in ('native-access-red.txt', 'packages/manifest.json', 'recovery/result.json',
                 'recovery/preparation.json', 'recovery/openocd.log'):
        proofs[name] = sha((PRIVATE / name).read_bytes())
    runner = adapter()
    for mode in SPECS:
        runner.bundle(mode)
    return dict(status='FIXED_READ_ONLY_SETTINGS_SNAPSHOT_OFFLINE_QUALIFIED',
                sources={name: sha((ROOT / name).read_bytes()) for name in SOURCES}, proofs=proofs,
                prior_restore_sha256=restore_sha, baseline_sha256=snapshot.original.BASE_SHA,
                diagnostic_sha256=DIAG_SHA, sectors=[5, 23], minimum_battery_percent=prior.MIN_BATTERY,
                service_snapshot_shapes=len(snapshot.READ_ARGUMENTS),
                scope='Read 12 fixed cached settings records twice and sample heap. One diagnostic and exact restore. No settings or acquisition commands.')


def preparation():
    require(json.loads(PLAN.read_text()) == sealed_data(), 'New snapshot source/proof seal differs')


async def post_boot_status(session, record):
    # Postimage verification and retirement can run in Paused. Stage and
    # restart still use the unmodified Stopped and no-keypad preflight.
    await prior.old.accepted.fresh_status(session, record)
    await prior.access.current(session, record)
    require(record['stopped_state'] in (2, 5) and record['active_error'] == 0 and record['driver_owner'] == 0
            and record['pin_required'] == 0 and record['power_mode'] == 1, 'Unexpected post-boot mower state')
    local = await prior.access.getter(session, 4664, 12)
    trust = await prior.access.getter(session, 4664, 8)
    require(local in (b'\0', b'\1') and trust == b'\0' and await session.service(4664, 0) == b'\0',
            'Unexpected post-boot authorization state')
    record['post_boot_auth'] = dict(local_operator=local[0], trusted_safety_pin=trust[0], session=0)


def adapter():
    runner = prior.old.isolated('collector_read_trial.py', 'settings_snapshot_trial_adapter')
    runner.PRIVATE, runner.PLAN, runner.DIAG_SHA, runner.SPECS = PRIVATE, PLAN, DIAG_SHA, SPECS
    runner.workers = SimpleNamespace(OUTPUT=snapshot.OUTPUT)
    runner.preparation = preparation
    original_kernel = runner.make_kernel

    def make_kernel(record):
        kernel = original_kernel(record)
        preflight = kernel.fresh_status

        async def fresh(session, current):
            if current.get('restart_frame_transmitted') is True and current.get('stage_acknowledged') is True:
                await post_boot_status(session, current)
            else:
                await preflight(session, current)

        kernel.fresh_status = fresh
        return kernel

    def claim_upload():
        with (PRIVATE / 'upload-attempt.json').open('x') as stream:
            json.dump({'plan_sha256': sha(PLAN.read_bytes()), 'scope': 'One matched pair transfer, preserve failures'}, stream)

    runner.make_kernel = make_kernel
    runner.admit_upload_attempt = claim_upload
    return runner


def audit(operation, payload):
    if operation == snapshot.SETTINGS_READ:
        require(payload in snapshot.READ_ARGUMENTS, 'Outside the fixed settings slices')
    elif operation == snapshot.HEAP_READ:
        require(not payload, 'Heap getter takes no arguments')
    else:
        management.audit(operation, payload)


def slice_bytes(result, raw, width):
    require(result == 0, 'Native settings read refused or contains invalid bytes')
    require(width in (4, 40) and len(raw) == 40 and not any(raw[width:]), 'Settings reply width or padding differs')
    return raw[:width]


async def read_records(get, record, persist):
    sweeps = []
    for sweep in range(2):
        records = []
        for index, slices in enumerate(snapshot.RECORD_CHUNKS):
            parts = []
            for offset, width in slices:
                result, raw = await get(snapshot.SETTINGS_READ, struct.pack('<III', snapshot.GROUP, offset, width))
                record['settings_reads'].append(dict(sweep=sweep, record=index, offset=offset, width=width,
                                                     result=result, payload_hex=raw.hex()))
                persist()
                parts.append(slice_bytes(result, raw, width))
            records.append(b''.join(parts))
        sweeps.append(records)
    require(sweeps[0] == sweeps[1], 'Settings differed between the two read sweeps')
    require(sweeps[0][8][0] == 0, 'Saved channel 8 is marked used')
    return sweeps[0]


async def collector_state(get):
    async def value(op, payload=b''):
        result, raw = await get(op, payload)
        require(result == 0, 'Native collector status refused')
        return management.decode_reply(op, raw)

    globals = {str(op[1]): await value(op) for op in management.GLOBALS}
    index = struct.pack('<I', 8)
    slot = {str(sub): await value((5412, sub), index) for sub in (11, 12, 19)}
    require(globals['0'] is True and globals['2'] is True and globals['5'] == 10
            and globals['13'] is True and globals['15'] is True and slot['11'] is False and slot['12'] is False
            and slot['19']['state']['raw'] == 0, 'Collector flags or channel 8 state changed')
    return dict(globals=globals, slot8=slot)


async def capture(run, record):
    runner = adapter()
    spec = runner.bundle('diagnostic', signed=True)
    kernel = runner.make_kernel(record)
    persist = lambda: save(run / 'result.json', record)
    device = prior.BLEDevice(prior.old.accepted.ADDRESS, 'AM440 iQ', None)
    async with prior.BleakClient(device, timeout=12, pair=False,
                                 winrt={'use_cached_services': False, 'address_type': 'public'}) as client:
        session = await prior.access.linked(client, record)
        original_prepare = session.prepare_request

        def guarded(packet):
            if packet[8] == 1:
                require(len(packet) >= 20 and packet[10] == 0, 'Unexpected settings snapshot frame')
                operation = struct.unpack_from('<HH', packet, 12)
                payload = packet[18:-2]
                require(len(payload) == int.from_bytes(packet[16:18], 'little'), 'Malformed snapshot length')
                audit(operation, payload)
            return original_prepare(packet)

        session.prepare_request = guarded

        async def get(operation, payload=b''):
            audit(operation, payload)
            packet = prior.frame(session.channel, b'\0\xaf' + struct.pack('<HHH', *operation, len(payload)) + payload)
            marker = b'\1\xaf' + struct.pack('<HH', *operation)
            reply = await session.exchange(packet, lambda item: len(item) >= 21 and item[10:16] == marker)
            require(len(reply) == int.from_bytes(reply[17:19], 'little') + 21, 'Snapshot response length differs')
            return reply[16], reply[19:-2]

        primary = None
        try:
            async with asyncio.timeout(120):
                await kernel.fingerprint_image(session, spec['target'], record, 'diagnostic_blocks', persist)
                record['service_authentication_started'] = True
                await session.authenticate_service(service_key(ROOT / 'private/tif-decompiled/TifBase.Robotics.MowerInterface.G4/Security.cs'))
                require(await session.service(4664, 0) == b'\2', 'Exact service authorization required')
                await prior.access.current(session, record)
                require(record['stopped_state'] in (2, 5) and record['active_error'] == 0 and record['driver_owner'] == 0,
                        'Stopped or Paused mower required for snapshot')
                record['collector_before'] = await collector_state(get)
                saved = await read_records(get, record, persist)
                record['collector_after'] = await collector_state(get)
                require(record['collector_before'] == record['collector_after'], 'Collector state changed during snapshot')
                result, raw = await get(snapshot.HEAP_READ)
                require(result == 0 and len(raw) == 12, 'Native heap getter refused or malformed')
                total, free, minimum = struct.unpack('<III', raw)
                require(0 <= minimum <= free <= total and total > 0, 'Native heap counters inconsistent')
                record['heap'] = dict(total=total, free=free, minimum_ever_free=minimum)
                record['records'] = [dict(index=index, bytes_hex=data.hex(), sha256=sha(data))
                                     for index, data in enumerate(saved)]
        except BaseException as error:
            primary = error
            raise
        finally:
            try:
                level = await session.service(4664, 0)
                require(level in (b'\0', b'\2'), 'Unexpected final link authorization')
                if level == b'\2':
                    require(record.get('service_authentication_started'), 'Unowned service login')
                    await session.service(4664, 15)
                require(await session.service(4664, 0) == b'\0', 'Snapshot logout failed')
                record['final_login_level'] = 0
            except Exception as error:
                record['logout_error'] = type(error).__name__ + ': ' + str(error)
                if primary is None:
                    raise
            finally:
                await prior.old.accepted.startup.close(client, session, record)
                persist()
    require(not record.get('connection_cleanup'), 'Snapshot link cleanup failed')
    record['status'] = 'EXACT_CACHED_SETTINGS_TWO_MATCHING_READ_SWEEPS'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group()
    for name in ('recovery', 'seal', 'sign', 'upload', 'capture', 'execute'):
        actions.add_argument('--' + name, action='store_true')
    parser.add_argument('--mode', choices=tuple(SPECS), default='diagnostic')
    for name in ('owner-ready', 'assembled-safe-space', 'pico-detached'):
        parser.add_argument('--' + name, action='store_true')
    args = parser.parse_args(argv)
    if args.recovery:
        recover_offline()
        print('MATCHING_SNAPSHOT_RECOVERY_OFFLINE_PASSED')
    elif args.seal:
        data = sealed_data()
        with PLAN.open('x') as stream:
            json.dump(data, stream, indent=2)
        print(data['status'])
    elif args.sign:
        adapter().sign()
        print('FIXED_SNAPSHOT_AND_RESTORE_SIGNATURES_VERIFIED_LOCALLY')
    elif args.upload or args.execute or args.capture:
        require(args.owner_ready and args.assembled_safe_space and args.pico_detached,
                'Fresh owner ready, stopped safe-space and detached Pico required')
        if not args.capture:
            command = ['--upload'] if args.upload else ['--execute', '--mode', args.mode]
            return adapter().main(command + ['--owner-ready', '--assembled-safe-space', '--pico-detached'])
        preparation()
        adapter().make_kernel({}).require_diagnostic('detached')
        run = PRIVATE / ('snapshot-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
        run.mkdir()
        with (PRIVATE / 'snapshot-attempt.json').open('x') as stream:
            json.dump({'run': str(run), 'scope': 'One read-only capture. Refusal stops further reads.'}, stream)
        record = dict(status='PREPARED_READ_ONLY_SETTINGS_SNAPSHOT', settings_reads=[], operator_pin_requests_sent=0,
                      preparation_sha256=sha(PLAN.read_bytes()))
        try:
            asyncio.run(capture(run, record))
            code = 0
        except Exception as error:
            record.update(status='SETTINGS_SNAPSHOT_STOPPED_NO_RETRY', error=type(error).__name__ + ': ' + str(error))
            code = 1
        save(run / 'result.json', record)
        print(record['status'], flush=True)
        return code
    else:
        print('OFFLINE_SNAPSHOT_TRIAL_NO_RADIO_OR_KEYS')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
