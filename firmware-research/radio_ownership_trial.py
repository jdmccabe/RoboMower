"""One stopped-state ownership snapshot and exact baseline restore."""
import argparse
import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import struct
from types import SimpleNamespace

import collector_settings_snapshot_trial as previous
import prepare_radio_ownership as patch
from ble_service_read import service_key
import wireless_verifier_host as verifier


ROOT, PRIVATE = patch.ROOT, patch.PRIVATE
PLAN = PRIVATE / 'trial-plan.json'
DIAG_SHA = '30ed0f648513716f743e6a5cc3bbc83c237fddf199ba1e03a9b0cf4dc8024b3c'
SPECS = {
    'diagnostic': ('cxu-36b66cd6ea2d8da5.bin', 'b71baf11d14f6817a6135e3012da3bec3fa7d4d4f83906d84a75b9cd91124204',
                   patch.original.BASE_SHA, DIAG_SHA),
    'restore': ('cxu-69b13d055b02f984.bin', '9816d3946af63899a8a8ec39f1a244345a8d2505ae589ea25054e1ccb4196abb',
                DIAG_SHA, patch.original.BASE_SHA),
}
SOURCES = tuple(sorted(set(previous.SOURCES) | {
    'continue_collector_capacity_trial.py', 'test_continue_collector_capacity_trial.py',
    'prepare_radio_ownership.py', 'test_radio_ownership.py',
    'radio_ownership_trial.py', 'test_radio_ownership_host.py',
}))
STATUS_GETTERS = frozenset((major, minor) for _, major, minor in previous.prior.access.startup.QUERIES) | {
    (4586, 2), (4586, 6), (5000, 25), (4736, 1), (4674, 1),
    (4664, 0), (4664, 8), (4664, 12), (4664, 15), (4664, 22), (4674, 2),
}
require, sha, save = previous.require, previous.sha, previous.save
isolated = previous.prior.old.isolated


def adapter():
    reuse = isolated('collector_settings_snapshot_trial.py', 'radio_ownership_snapshot_adapter')
    reuse.PRIVATE, reuse.PLAN, reuse.DIAG_SHA, reuse.SPECS = PRIVATE, PLAN, DIAG_SHA, SPECS
    reuse.snapshot, reuse.preparation = SimpleNamespace(OUTPUT=patch.OUTPUT), preparation
    # Use the already qualified PIN-off handling of the native local-operator
    # flag. It keeps the STOP, image, power, FOTA and safety-PIN checks.
    policy = isolated('continue_collector_capacity_trial.py', 'radio_ownership_local_operator')
    policy.trial = SimpleNamespace(reuse_trial=lambda: reuse, isolated=isolated, sha=sha)
    policy.PLAN = PLAN
    return policy.adapter()


def recover_offline():
    recovery = isolated('collector_read_recovery.py', 'radio_ownership_recovery')
    recovery.DIRECTORY = PRIVATE / 'recovery'
    recovery.patch = SimpleNamespace(BASELINE=patch.original.BASELINE, BASE_SHA=patch.original.BASE_SHA,
                                     build=patch.build)
    recovery.prepare()
    result = recovery.check()
    require(result['status'] == 'NEW_5_23_RECOVERY_15_OFFLINE_CASES_PASSED', 'Radio recovery checks failed')


def previous_restore():
    root = ROOT / 'private/onboard-logging-20261103/collector-split-20261106'
    claim = json.loads((root / 'restore-attempt.json').read_bytes())
    run = Path(claim['run']).resolve(strict=True)
    require(run.is_relative_to(root.resolve()), 'Prior restore is outside its owned directory')
    raw = (run / 'result.json').read_bytes()
    public = json.loads((ROOT.parent / 'docs/verification/native-collector-split-2026-11-05.json').read_bytes())
    require(sha(raw) == public['live']['restore']['result_sha256'], 'Prior baseline receipt differs')
    record = json.loads(raw)
    require(record['status'] == 'SIGNED_WORKER_TARGET_WIRELESSLY_VERIFIED_OWN_STAGE_RETIRED'
            and record['expected_after_sha256'] == patch.original.BASE_SHA
            and record['stage_retirement_acknowledged'] and record['final_login_level'] == '00'
            and record['full_image_verified_by_block_fingerprints'], 'Prior baseline restore incomplete')
    verifier.check_blocks(record['after_blocks'], patch.original.BASELINE.read_bytes())
    return sha(raw)


def seal_data():
    proofs = {}
    for name, count in (('native-v1.txt', 15), ('host-v2.txt', 8)):
        raw = (PRIVATE / name).read_bytes()
        text = raw.decode().replace('\r\n', '\n')
        require(f'Ran {count} tests' in text and text.endswith('\nOK\n') and 'FAILED' not in text,
                'Passing radio diagnostic checks required')
        proofs[name] = sha(raw)
    folder = PRIVATE / 'recovery'
    result = json.loads((folder / 'result.json').read_bytes())
    prep = json.loads((folder / 'preparation.json').read_bytes())
    require(result['status'] == 'NEW_5_23_RECOVERY_15_OFFLINE_CASES_PASSED'
            and result['cases'] == 15 and result['hardware_access'] is False
            and result['native_exit_code'] == 0 and result['baseline_sha256'] == patch.original.BASE_SHA
            and result['log_sha256'] == sha((folder / 'openocd.log').read_bytes())
            and result['preparation_sha256'] == sha((folder / 'preparation.json').read_bytes()),
            'Matching radio recovery proof required')
    for directory, files in ((ROOT, prep['sources']), (folder, prep['generated'])):
        for name, digest in files.items():
            require(sha((directory / name).read_bytes()) == digest, 'Recovery source or artifact differs')
    require(sha((folder / 'fixtures/candidate-candidate.bin').read_bytes()) == DIAG_SHA,
            'Recovery candidate differs')
    for name in ('packages/manifest.json', 'recovery/result.json', 'recovery/preparation.json', 'recovery/openocd.log'):
        proofs[name] = sha((PRIVATE / name).read_bytes())
    runner = adapter()
    for mode in SPECS:
        runner.bundle(mode)
    return dict(status='READ_ONLY_RADIO_OWNERSHIP_PAIR_OFFLINE_QUALIFIED',
                sources={name: sha((ROOT / name).read_bytes()) for name in SOURCES}, proofs=proofs,
                prior_restore_sha256=previous_restore(), diagnostic_sha256=DIAG_SHA,
                baseline_sha256=patch.original.BASE_SHA, sectors=[5, 23], minimum_battery_percent=25,
                scope='Two fixed ownership snapshots and exact firmware restore. Radio control remains gated by their result.')


def preparation():
    require(json.loads(PLAN.read_bytes()) == seal_data(), 'Radio ownership source or proof seal differs')


def audit(operation, payload):
    if operation == patch.OPERATION:
        require(payload == patch.ARGUMENT, 'Only the reserved ownership snapshot is admitted')
    elif operation in STATUS_GETTERS:
        require(not payload, 'This status or authorization operation takes no arguments')
    elif operation == (4664, 10):
        require(payload == b'\2', 'Only service authentication is admitted')
    elif operation == (4664, 11):
        require(len(payload) == 256, 'Exact RSA service response width required')
    elif operation == (5826, 1):
        prefix = b'\1\1\0' + verifier.builder.PREFIX
        require(payload.startswith(prefix) and payload.endswith(b'\0')
                and len(payload) == len(prefix) + 7, 'Fixed fingerprint name required')
        require(all(value in b'0123456789abcdef' for value in payload[len(prefix):-1]),
                'Fingerprint offset must be six lowercase hex digits')
        offset = int(payload[len(prefix):-1], 16)
        require(0 <= offset < 0x200000 and offset % 0x4000 == 0, 'Fixed internal flash block required')
    else:
        raise RuntimeError('Outside the radio ownership snapshot scope')


def decode(raw):
    require(len(raw) == patch.REPLY.size, 'Ownership reply width differs')
    values = dict(zip(patch.FIELDS, patch.REPLY.unpack(raw)))
    require(values['magic'] == patch.MAGIC and values['schema'] == 1, 'Ownership reply schema differs')
    queues = [values[name] for name in ('link_queue', 'radio_queue', 'uart_queue', 'default_queue')]
    require(all(0x20000000 <= value <= 0x2004fffc and value % 4 == 0 for value in queues),
            'Native task queue handles are invalid')
    values['shared_task_queue'] = len(set(queues)) == 1
    values['stock_port_ready'] = (
        values['uart_base'] == 0x40004c00 and values['baud'] == 460800
        and values['uart_open'] & 0xff == 1 and values['uart_tx_busy'] & 0xff == 0
        and values['uart_mode'] & 0xff == 0 and values['iport_flags'] & 0xff == 1
        and values['radio_flags'] >> 24 == 0 and values['prevent_restart'] & 0xff == 0
        and values['rx_buffer'] == values['rx_memory'] == 0x2001deb4
        and values['tx_buffer'] == 0x2001eeb4
        and values['rx_peripheral'] == 0x40004c04
        and values['rx_cr'] & ((7 << 25) | (3 << 6) | 0x101) == (1 << 27) | 0x101
        and values['tx_cr'] & 1 == 0 and values['uart_brr'] != 0
        and values['uart_cr1'] & 0x200c == 0x200c and values['uart_cr3'] & 0xc0 == 0xc0
        and values['boot_odr'] & (1 << 12) == 0 and values['reset_odr'] & (1 << 15) == 0)
    return values


async def read_snapshots(get, record, persist):
    for _ in range(2):
        result, raw = await get(patch.OPERATION, patch.ARGUMENT)
        require(result == 0, 'Ownership diagnostic refused; no retry')
        record['snapshots'].append(decode(raw))
        persist()
    queue_names = ('link_queue', 'radio_queue', 'uart_queue', 'default_queue')
    require(all(record['snapshots'][0][name] == record['snapshots'][1][name] for name in queue_names),
            'Native task queue mapping changed during observation')
    record['shared_task_queue'] = all(row['shared_task_queue'] for row in record['snapshots'])
    record['stock_port_ready'] = all(row['stock_port_ready'] for row in record['snapshots'])


async def capture(run, record, runner):
    persist = lambda: save(run / 'result.json', record)
    spec = runner.bundle('diagnostic', signed=True)
    kernel = runner.make_kernel(record)
    device = previous.prior.BLEDevice(previous.prior.old.accepted.ADDRESS, 'AM440 iQ', None)
    async with previous.prior.BleakClient(device, timeout=12, pair=False,
                                         winrt={'use_cached_services': False, 'address_type': 'public'}) as client:
        session = await previous.prior.access.linked(client, record)
        prepare = session.prepare_request

        def guarded(packet):
            if packet[8] == 1:
                require(len(packet) >= 20 and packet[10] == 0, 'Unexpected ownership frame')
                operation, width = struct.unpack_from('<HH', packet, 12), int.from_bytes(packet[16:18], 'little')
                payload = packet[18:-2]
                require(len(payload) == width, 'Malformed ownership frame')
                audit(operation, payload)
                key = '%s/%s' % operation
                record['rpc_counts'][key] = record['rpc_counts'].get(key, 0) + 1
            return prepare(packet)

        session.prepare_request = guarded

        async def get(operation, payload):
            audit(operation, payload)
            packet = previous.prior.frame(session.channel, b'\0\xaf' + struct.pack('<HHH', *operation, len(payload)) + payload)
            response = await session.exchange(packet, lambda item: len(item) >= 21
                and item[4:8] == session.channel.to_bytes(4, 'little')
                and item[10:16] == b'\1\xaf' + struct.pack('<HH', *operation))
            require(len(response) == int.from_bytes(response[17:19], 'little') + 21, 'Ownership reply framing differs')
            return response[16], response[19:-2]

        primary = None
        try:
            async with asyncio.timeout(120):
                await kernel.fingerprint_image(session, spec['target'], record, 'diagnostic_blocks', persist)
                record['exact_diagnostic_image_verified'] = True
                await previous.prior.access.current(session, record)
                require(record['stopped_state'] in (2, 5) and record['active_error'] == 0
                        and record['driver_owner'] == 0 and record['power_mode'] == 1,
                        'Stationary active Main required')
                record['service_authentication_started'] = True
                await session.authenticate_service(service_key(ROOT / 'private/tif-decompiled/TifBase.Robotics.MowerInterface.G4/Security.cs'))
                require(await session.service(4664, 0) == b'\2', 'Service authorization required')
                await read_snapshots(get, record, persist)
                await previous.prior.access.current(session, record)
                require(record['stopped_state'] in (2, 5) and record['active_error'] == 0
                        and record['driver_owner'] == 0 and record['power_mode'] == 1,
                        'Ownership observation did not remain stationary')
        except BaseException as error:
            primary = error
            raise
        finally:
            try:
                level = await session.service(4664, 0)
                require(level in (b'\0', b'\2'), 'Unexpected final authorization')
                if level == b'\2':
                    require(record.get('service_authentication_started'), 'Unowned service authorization')
                    await session.service(4664, 15)
                require(await session.service(4664, 0) == b'\0', 'Ownership snapshot logout failed')
                record['final_login_level'] = 0
            except Exception as error:
                record['logout_error'] = type(error).__name__ + ': ' + str(error)
                if primary is None:
                    raise
            finally:
                await previous.prior.old.accepted.startup.close(client, session, record)
                persist()
    require(not record.get('connection_cleanup'), 'Ownership capture cleanup failed')
    record['status'] = 'TWO_RADIO_OWNERSHIP_SNAPSHOTS_CAPTURED'


def run_capture(runner):
    preparation()
    runner.make_kernel({}).require_diagnostic('detached')
    run = PRIVATE / ('capture-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    run.mkdir()
    with (PRIVATE / 'capture-attempt.json').open('x') as stream:
        json.dump({'run': str(run), 'scope': 'Two fixed observations, no replay'}, stream)
    record = dict(status='RADIO_OWNERSHIP_CAPTURE_PENDING', snapshots=[], rpc_counts={}, operator_pin_requests_sent=0)
    try:
        asyncio.run(capture(run, record, runner))
        code = 0
    except Exception as error:
        record.update(status='RADIO_OWNERSHIP_CAPTURE_STOPPED', error=type(error).__name__ + ': ' + str(error))
        code = 1
    save(run / 'result.json', record)
    print(record['status'], flush=True)
    return code, record


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group()
    for action in ('recovery', 'seal', 'sign', 'upload', 'execute', 'capture', 'run'):
        actions.add_argument('--' + action, action='store_true')
    parser.add_argument('--mode', choices=tuple(SPECS), default='diagnostic')
    for flag in ('owner-ready', 'assembled-safe-space', 'pico-detached'):
        parser.add_argument('--' + flag, action='store_true')
    args = parser.parse_args(argv)
    if args.recovery:
        recover_offline()
    elif args.seal:
        value = seal_data()
        with PLAN.open('x') as stream:
            json.dump(value, stream, indent=2)
        print(value['status'])
    elif args.sign:
        adapter().sign()
        print('RADIO_OWNERSHIP_PAIR_SIGNED_AND_VERIFIED_LOCALLY')
    elif args.upload or args.execute or args.capture or args.run:
        require(args.owner_ready and args.assembled_safe_space and args.pico_detached,
                'Fresh owner-confirmed physical STOP, safe space and detached Pico required')
        preparation()
        runner = adapter()
        flags = ['--owner-ready', '--assembled-safe-space', '--pico-detached']
        if args.upload or args.execute:
            command = ['--upload'] if args.upload else ['--execute', '--mode', args.mode]
            return runner.main(command + flags)
        if args.run:
            for command in (['--upload'], ['--execute', '--mode', 'diagnostic']):
                code = runner.main(command + flags)
                if code:
                    return code
        code, record = run_capture(runner)
        if args.run:
            require(record.get('exact_diagnostic_image_verified') and record.get('final_login_level') == 0
                    and not record.get('connection_cleanup'), 'Incomplete capture needs review before restore')
            if record.get('stopped_state') != 2:
                print('PHYSICAL_STOP_REQUIRED_BEFORE_EXACT_RESTORE', flush=True)
                return 3
            restored = runner.main(['--execute', '--mode', 'restore'] + flags)
            return restored or code
        return code
    else:
        patch.audit_model()
        print('OFFLINE_RADIO_OWNERSHIP_PAIR_NO_MOWER_ACTION')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
