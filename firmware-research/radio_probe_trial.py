"""One closed-case ROM probe and exact restore using the signed Main pair."""
import argparse
import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import struct
from types import SimpleNamespace

import prepare_radio_probe as patch
import radio_ownership_trial as ownership
from ble_service_read import service_key


ROOT, PRIVATE = patch.ROOT, patch.PRIVATE
PLAN = PRIVATE / 'trial-plan.json'
BASE_SHA = patch.original.BASE_SHA
DIAG_SHA = '9506ae3c4e67c9fb9dd9cb31d4f44b94039b68763baa77a186577da9b5550444'
SPECS = {
    'diagnostic': ('cxu-c0db4984239cee6d.bin', '4fd498c657f7840db9ef67ba42de2469cef160f0f68def6d08ec32e061ebb0be',
                   BASE_SHA, DIAG_SHA),
    'restore': ('cxu-62db3403f362b1db.bin', '9816d3946af63899a8a8ec39f1a244345a8d2505ae589ea25054e1ccb4196abb',
                DIAG_SHA, BASE_SHA),
}
SOURCES = tuple(sorted(set(ownership.SOURCES) | {
    'prepare_radio_probe.py', 'radio_probe_trial.py', 'test_radio_probe_workers.py', 'test_radio_probe_host.py',
    'test_native_staged_loader.py', 'test_ram_flash_worker.py',
}))
FLAGS = ('--owner-ready', '--assembled-safe-space', '--pico-detached')
IDLE, ARMED, ACTIVE, FINISHED, REFUSED, RECOVERY_REQUIRED = range(6)
SNAPSHOT_FIELDS = ('snapshot_phase', 'snapshot_uart_status', 'snapshot_rx_flags', 'snapshot_tx_flags',
                   'snapshot_rx_remaining', 'snapshot_tx_remaining', 'snapshot_enabled_streams')
REPORT_FIELDS = ('magic', 'schema', 'status', 'uart_phase', 'outcome', 'rom_phase',
                 'security_flags', 'eco_version', 'flash_crypt_count', 'rom_status_error', 'rx_bytes', 'elapsed_ms',
                 *SNAPSHOT_FIELDS, 'tx_started', 'rx_before_first_tx', 'deadline_rom_phase', 'rx_prefix_length')
prior = ownership.previous.prior
require, sha, save = ownership.require, ownership.sha, ownership.save


def adapter():
    reuse = ownership.isolated('radio_ownership_trial.py', 'scheduled_radio_probe_adapter')
    reuse.PRIVATE, reuse.PLAN, reuse.DIAG_SHA, reuse.SPECS = PRIVATE, PLAN, DIAG_SHA, SPECS
    reuse.patch, reuse.preparation = patch, preparation
    return reuse.adapter()


def previous_trial():
    root = patch.PREVIOUS.resolve(strict=True)
    witness = json.loads((ROOT.parent / 'docs/verification/radio-probe-v2-live-2026-11-09.json').read_bytes())
    digests = {'probe': witness['probe']['receipt_sha256'],
               'restore': witness['installations']['restore']['receipt_sha256']}
    records = {}
    for role, expected in digests.items():
        claim = json.loads((root / f'{role}-attempt.json').read_bytes())
        run = Path(claim['run']).resolve(strict=True)
        require(run.is_relative_to(root), 'Prior trial path differs')
        raw = (run / 'result.json').read_bytes()
        require(sha(raw) == expected, 'Prior trial receipt differs')
        records[role] = json.loads(raw)
    probe, restore = records['probe'], records['restore']
    require(probe['status'] == 'RADIO_RETURNED_WITHOUT_VERIFIED_ROM_INFO'
            and probe['result']['outcome'] == 3 and probe['result']['rom_phase'] == 8
            and probe['result']['rx_bytes'] == 117 and probe['result']['fault_phase'] == 0
            and probe['ready_for_exact_restore'], 'Archived SYNC deadline and radio return required')
    require(restore['expected_after_sha256'] == BASE_SHA and restore['expected_before_sha256'] != DIAG_SHA
            and restore['stage_retirement_acknowledged'] and restore['full_image_verified_by_block_fingerprints']
            and restore['final_login_level'] == '00',
            'Exact live baseline restore required')
    ownership.verifier.check_blocks(restore['after_blocks'], patch.original.BASELINE.read_bytes())
    return digests


def sealed_data():
    patch.qualified_arm(patch.ARM_BUILD)
    proof_names = ['packages/manifest.json', 'arm/manifest.json', 'arm/symbols.json', 'arm/wifi-probe-check.json',
                   'recovery/preparation.json', 'recovery/result.json', 'recovery/openocd.log',
                   'deadline-regression-before.txt']
    require('AssertionError: Missing UART/DMA state at SYNC deadline'
            in (PRIVATE / 'deadline-regression-before.txt').read_text(), 'Missing original deadline regression')
    for name, tests in (('native-v3.txt', 19), ('host-v3.txt', 7)):
        report = (PRIVATE / name).read_text()
        require(f'Ran {tests} tests' in report and '\nOK\n' in report and 'FAILED' not in report,
                'Complete passing probe package checks required')
        proof_names.append(name)
    folder = PRIVATE / 'recovery'
    result = json.loads((folder / 'result.json').read_bytes())
    prep = json.loads((folder / 'preparation.json').read_bytes())
    require(result['status'] == 'NEW_5_23_RECOVERY_15_OFFLINE_CASES_PASSED'
            and result['cases'] == 15 and result['native_exit_code'] == 0 and result['hardware_access'] is False
            and result['log_sha256'] == sha((folder / 'openocd.log').read_bytes())
            and result['preparation_sha256'] == sha((folder / 'preparation.json').read_bytes())
            and sha((folder / 'fixtures/candidate-candidate.bin').read_bytes()) == DIAG_SHA,
            'Matching probe recovery qualification required')
    for directory, hashes in ((ROOT, prep['sources']), (folder, prep['generated'])):
        for name, digest in hashes.items():
            require(sha((directory / name).read_bytes()) == digest, 'Probe recovery source or fixture differs')
    for mode in SPECS:
        adapter().bundle(mode)
    return dict(status='RADIO_PROBE_PAIR_OFFLINE_QUALIFIED',
                sources={name: sha((ROOT / name).read_bytes()) for name in SOURCES},
                proofs={name: sha((PRIVATE / name).read_bytes()) for name in proof_names},
                prior_trial_receipts=previous_trial(), diagnostic_sha256=DIAG_SHA, baseline_sha256=BASE_SHA,
                minimum_battery_percent=prior.MIN_BATTERY, sectors=[5, 23],
                scope='One owner-authorized UART4 ROM security query, local radio recovery and exact Main restore.')


def preparation():
    require(json.loads(PLAN.read_bytes()) == sealed_data(), 'Radio probe source or proof seal differs')


def decode(raw):
    header_bytes = patch.REPORT.size
    require(header_bytes <= len(raw) <= header_bytes + patch.PREFIX_LIMIT, 'ROM probe reply width differs')
    result = dict(zip(REPORT_FIELDS, patch.REPORT.unpack_from(raw)))
    prefix = raw[header_bytes:]
    require(result['magic'] == patch.MAGIC and result['schema'] == patch.SCHEMA
            and result['status'] <= RECOVERY_REQUIRED and result['uart_phase'] <= 9
            and result['outcome'] <= 5 and result['rom_phase'] <= 8
            and result['flash_crypt_count'] <= 255 and result['rom_status_error'] <= 0xffff
            and result['rx_bytes'] <= 1024 and result['tx_started'] <= 2
            and result['rx_before_first_tx'] <= result['rx_bytes']
            and (result['tx_started'] or result['rx_before_first_tx'] == 0), 'ROM probe reply schema differs')
    phase = result['snapshot_phase']
    require(phase <= 5 and result['snapshot_uart_status'] <= 0x3ff
            and (result['snapshot_rx_flags'] | result['snapshot_tx_flags']) & ~0x3d == 0
            and max(result['snapshot_rx_remaining'], result['snapshot_tx_remaining']) <= 0xffff
            and result['snapshot_enabled_streams'] <= 3, 'UART snapshot fields differ')
    deadline = result['rom_phase'] == 8 and result['outcome'] in (3, 5)
    if deadline:
        rom_at_deadline = result['deadline_rom_phase']
        require(phase > 0 and rom_at_deadline <= 3 and result['tx_started'] == (0, 1, 1, 2)[rom_at_deadline],
                'Inconsistent SYNC deadline snapshot')
        remaining = result['snapshot_rx_remaining']
        expected_prefix = (min(patch.PREFIX_LIMIT, 1024 - remaining)
                           if result['status'] >= FINISHED and phase >= 2 and remaining <= 1024 else 0)
    else:
        require(result['outcome'] != 3 and result['deadline_rom_phase'] == 0, 'Missing UART deadline snapshot')
        if phase:
            require(phase in (1, 5) and result['outcome'] in (4, 5), 'Unexpected UART fault snapshot')
        else:
            require(result['outcome'] != 4 and not any(result[key] for key in SNAPSHOT_FIELDS[1:]),
                    'Missing or inconsistent UART fault snapshot')
        expected_prefix = 0
    require(len(prefix) == result['rx_prefix_length'] == expected_prefix, 'ROM receive prefix length differs')
    if result['status'] == FINISHED:
        require(result['uart_phase'] == 8 and result['outcome'] in (1, 2, 3, 4),
                'Completed probe has an inconsistent UART result')
    result['security_info_verified'] = (
        result['status'] == FINISHED and result['outcome'] == 1 and result['rom_phase'] == 4
        and result['rx_bytes'] > 0 and result['rom_status_error'] == 0 and result['tx_started'] == 2
    )
    result['rx_prefix_hex'] = prefix.hex()
    result['tx_completed_at_deadline'] = (bool(result['tx_started'] and result['snapshot_tx_remaining'] == 0
                                               and not result['snapshot_enabled_streams'] & 2
                                               and result['snapshot_uart_status'] & 0x40) if deadline else None)
    return result


def audit(operation, payload, may_arm):
    if operation == patch.START:
        require(may_arm and not payload, 'Only one explicitly authorized ROM probe arm is admitted')
    elif operation == patch.RESULT:
        require(payload == patch.ARGUMENT, 'Only the fixed ROM probe result may be read')
    else:
        ownership.audit(operation, payload)


@asynccontextmanager
async def connection(record, name):
    device = prior.BLEDevice(prior.old.accepted.ADDRESS, 'AM440 iQ', None)
    async with prior.BleakClient(device, timeout=12, pair=False,
                                 winrt={'use_cached_services': False, 'address_type': 'public'}) as client:
        session = await prior.access.linked(client, record)
        link = record.setdefault(name, {'rpc_counts': {}})
        before = session.prepare_request

        def guarded(packet):
            if packet[8] == 1:
                require(len(packet) >= 20 and packet[10] == 0, 'Unexpected ROM probe frame')
                op = struct.unpack_from('<HH', packet, 12)
                payload = packet[18:-2]
                require(len(payload) == int.from_bytes(packet[16:18], 'little'), 'Malformed ROM probe frame')
                key = '%s/%s' % op
                audit(op, payload, bool(link.get('arm_permitted')) and not link['rpc_counts'].get(key))
                link['rpc_counts'][key] = link['rpc_counts'].get(key, 0) + 1
            return before(packet)

        session.prepare_request = guarded
        try:
            yield session, link
        finally:
            if client.is_connected:
                try:
                    level = await session.service(4664, 0)
                    require(level in (b'\0', b'\2'), 'Unexpected authorization at probe close')
                    if level == b'\2':
                        require(link.get('authentication_started'), 'Unowned probe authorization')
                        await session.service(4664, 15)
                    require(await session.service(4664, 0) == b'\0', 'Probe logout failed')
                    link['final_login_level'] = 0
                except Exception as error:
                    link['logout_error'] = str(error)
                finally:
                    await prior.old.accepted.startup.close(client, session, link)
            else:
                link['disconnected'] = True


async def authenticate(session, link):
    require(await session.service(4664, 0) == b'\0', 'Fresh public probe link required')
    link['authentication_started'] = True
    key = service_key(ROOT / 'private/tif-decompiled/TifBase.Robotics.MowerInterface.G4/Security.cs')
    await session.authenticate_service(key)
    require(await session.service(4664, 0) == b'\2', 'Service authorization required')


async def rpc(session, operation, payload=b''):
    packet = prior.frame(session.channel, b'\0\xaf' + struct.pack('<HHH', *operation, len(payload)) + payload)
    marker = b'\1\xaf' + struct.pack('<HH', *operation)
    reply = await session.exchange(packet, lambda item: len(item) >= 21 and item[10:16] == marker
                                   and item[4:8] == session.channel.to_bytes(4, 'little'))
    require(len(reply) == int.from_bytes(reply[17:19], 'little') + 21, 'ROM probe response frame differs')
    require(reply[16] == 0, 'ROM probe operation refused')
    return reply[19:-2]


async def ready(session, record, *, for_write):
    await prior.access.current(session, record)
    prior.access.startup.admit(record['live_queries'])
    require(record['stopped_state'] == 2 and record['driver_owner'] == record['active_error'] == 0
            and record['power_mode'] == 1 and record['pin_required'] == 0, 'Native Stopped, awake, PIN-off Main required')
    if for_write:
        require(record['live_queries'][2]['value'] >= prior.MIN_BATTERY, 'Battery below the agreed 25% minimum')


async def readback(spec, kernel, record, persist):
    # Reconnection attempts only reestablish a link after the radio reset.
    # The reserved read is sent once, even if its reply is lost.
    for attempt in range(1, 5):
        try:
            async with connection(record, 'return_link') as (session, link):
                await authenticate(session, link)
                record['result_transmission_begun'] = True
                persist()
                result = decode(await rpc(session, patch.RESULT, patch.ARGUMENT))
                record['result'] = result
                require(result['status'] not in (ARMED, ACTIVE), 'Probe still owns the radio')
                await kernel.fingerprint_image(session, spec['target'], record, 'after_probe_blocks', persist)
                await ready(session, record, for_write=True)
            require(link.get('final_login_level') == 0 and not link.get('connection_cleanup'), 'Radio return link cleanup incomplete')
            record['ready_for_exact_restore'] = True
            record['rom_response_verified'] = result['security_info_verified']
            return
        except Exception as error:
            record.setdefault('return_errors', []).append({'attempt': attempt, 'error': type(error).__name__ + ': ' + str(error)})
            persist()
            if record.get('result_transmission_begun') or record.get('return_link', {}).get('authentication_started') or attempt == 4:
                raise
            await asyncio.sleep(3)


async def capture(run, record, runner):
    persist = lambda: save(run / 'result.json', record)
    spec = runner.bundle('diagnostic', signed=True)
    kernel = runner.make_kernel(record)
    async with asyncio.timeout(180):
        try:
            async with connection(record, 'arm_link') as (session, link):
                await kernel.fingerprint_image(session, spec['target'], record, 'before_probe_blocks', persist)
                await ready(session, record, for_write=True)
                await authenticate(session, link)
                initial = decode(await rpc(session, patch.RESULT, patch.ARGUMENT))
                require(initial['status'] == IDLE, 'Probe already armed or completed')
                link['arm_permitted'] = True
                record['arm_transmission_begun'] = True
                persist()
                require(await rpc(session, patch.START) == b'', 'Unexpected probe arm acknowledgement')
                record['arm_acknowledged'] = True
                persist()
        except Exception as error:
            record['arm_error'] = type(error).__name__ + ': ' + str(error)
            persist()
            if not record.get('arm_transmission_begun'):
                raise
        # The existing mower timer finishes the exchange without a PC link.
        await asyncio.sleep(3)
        await readback(spec, kernel, record, persist)


def run_capture(runner):
    runner.make_kernel({}).require_diagnostic('detached')
    run = PRIVATE / ('probe-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    run.mkdir()
    with (PRIVATE / 'probe-attempt.json').open('x') as out:
        json.dump({'run': str(run), 'scope': 'One radio probe arm, no replay'}, out)
    record = dict(status='RADIO_ROM_PROBE_PENDING', operator_pin_requests_sent=0)
    save(run / 'result.json', record)
    try:
        asyncio.run(capture(run, record, runner))
        record['status'] = ('RADIO_ROM_INFO_VERIFIED_AND_STOCK_BLUETOOTH_RETURNED'
                            if record['rom_response_verified'] else 'RADIO_RETURNED_WITHOUT_VERIFIED_ROM_INFO')
    except Exception as error:
        record.update(status='RADIO_PROBE_STOPPED_PRESERVE_EVIDENCE', error=type(error).__name__ + ': ' + str(error))
    save(run / 'result.json', record)
    print(record['status'], flush=True)
    return record


async def preflight():
    record = {}
    async with connection(record, 'readiness') as (session, _):
        await ready(session, record, for_write=False)
    require(record['readiness'].get('final_login_level') == 0
            and not record['readiness'].get('connection_cleanup'), 'Readiness link cleanup incomplete')
    print(json.dumps({'native_stopped_state': record['stopped_state'], 'battery_percent': record['live_queries'][2]['value'],
                      'minimum_battery_percent': prior.MIN_BATTERY}))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group()
    for name in ('seal', 'sign', 'preflight', 'run'):
        actions.add_argument('--' + name, action='store_true')
    for flag in FLAGS:
        parser.add_argument(flag, action='store_true')
    args = parser.parse_args(argv)
    if args.seal:
        data = sealed_data()
        with PLAN.open('x') as out:
            json.dump(data, out, indent=2)
        print(data['status'])
    elif args.sign:
        adapter().sign()
        print('SCHEDULED_RADIO_PROBE_AND_EXACT_RESTORE_SIGNED_LOCALLY')
    elif args.preflight:
        asyncio.run(preflight())
    elif args.run:
        require(args.owner_ready and args.assembled_safe_space and args.pico_detached,
                'Owner authorization, assembled safe space and detached Pico required')
        preparation()
        runner = adapter()
        for command in (['--upload'], ['--execute', '--mode', 'diagnostic']):
            code = runner.main(command + list(FLAGS))
            if code:
                return code
        record = run_capture(runner)
        require(record.get('ready_for_exact_restore'), 'Preserve probe state for review before restore')
        restored = runner.main(['--execute', '--mode', 'restore'] + list(FLAGS))
        return restored or (0 if record.get('rom_response_verified') else 2)
    else:
        patch.audit_model()
        print('OFFLINE_FIXED_RADIO_PROBE_METADATA_CHECKED')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
