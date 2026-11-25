"""Test the observed TLS blocker without installing firmware or changing hosts.

Temporarily pause the owned collector, run a fixed native TLS-off program,
restore its exact telemetry profile and let the installed owner connect.
Cleanup stops collection, disconnects its socket if needed, restores TLS on,
restores the profile and verifies the original12 settings records. No motion,
PIN, firmware or vendor-host write. This raw diagnostic earns no TLS/HMAC credit.
"""
import argparse
import asyncio
from hashlib import sha256
import json
import os
import struct
import threading

import logging_owner_workers as workers
import logging_owner_connection as connection
import logging_tls_profile as profile
import logging_network_trial as common
from existing_python_firewall import ExistingPythonAllowance
from record_json import save

ROOT = workers.ROOT
PRIVATE = ROOT / 'private/logging-tls-20261120'
PLAN = PRIVATE / 'plan.json'
require, provision = common.require, common.provision
ORIGINAL = provision.profile.build_config()
PROGRAMS = {mode: profile.build_config(mode) for mode in profile.MODES}
SOURCES = ('logging_tls_profile.py', 'logging_tls_trial.py', 'test_logging_tls_trial.py',
    'logging_network_trial.py', 'logging_collector_transaction.py', 'logging_collector_profile.py',
    'collector_acquisition.py', 'service_login_diagnostic.py', 'record_json.py',
    'logging_owner_connection.py', 'wifi_saved_collector_log.py', 'wifi_file_probe.py', 'existing_python_firewall.py',
    'logging_network_profile.py', 'test_collector_command_file.py', 'onboard_logger/inspect_bindings.py',
    'trace_auth_challenge.py', 'ble_status.py', 'capture_firmware_preflight.py')


class Session(common.Session):
    def prepare_request(self, packet):
        if packet[8] == 1 and len(packet) >= 20:
            require(struct.unpack_from('<HH', packet, 12) != profile.TLS, 'No direct PC TLS setter')
        return super().prepare_request(packet)


def decode_tls(code, raw):
    require(code == 0 and raw in (struct.pack('<I?', 1, False), struct.pack('<I?', 1, True)),
            'Exact socket1 TLS getter required')
    return raw[-1] == 1


async def tls(session):
    return decode_tls(*await session.rpc((5092, 8), struct.pack('<I', 1)))


def permitted(before, after):
    return ((before == ORIGINAL and after in PROGRAMS.values())
            or (before in PROGRAMS.values() and after == ORIGINAL))


async def replace(session, before, after, record, label, persist):
    require(permitted(before, after), 'Only original/fixed TLS diagnostic profile transitions')
    require((await session.debug())['state'] == 0, 'Idle owned collector required')
    require(await provision.io.read_closed(session, profile.collector.COMMAND_PATH, len(before)) == before,
            'Owned profile preimage differs')
    row = dict(started=True, before_sha256=sha256(before).hexdigest(), target_sha256=sha256(after).hexdigest())
    record.setdefault('profile_writes', {})[label] = row
    persist()
    code, handle = await session.file(2, b'\0\0\1\1\1' + profile.collector.COMMAND_PATH.encode() + b'\0')
    require(code == 0 and len(handle) == 4, 'Fixed profile write open refused')
    try:
        for offset in range(0, len(after), 128):
            part = after[offset:offset + 128]
            width = struct.pack('<I', len(part))
            require(await session.file(5, handle + width + part) == (0, width), 'Fixed profile write acknowledgement differs')
    finally:
        require(await session.file(3, handle) == (0, b''), 'Fixed profile write close refused')
    require(await provision.io.read_closed(session, profile.collector.COMMAND_PATH, len(after)) == after,
            'Complete fixed profile readback differs')
    row['verified'] = True
    persist()


async def start_original(session, record, label, persist):
    require((await session.debug())['state'] == 0, 'Idle owned collector required before resume')
    require(await provision.io.read_closed(session, profile.collector.COMMAND_PATH, len(ORIGINAL)) == ORIGINAL,
            'Exact original telemetry profile required')
    await common.ready(session)
    provision.login.trace.durable_claim(PRIVATE / (label + '-attempt.json'), dict(scope='One exact original collector resume; no mower motion'))
    record[label + '_sent'] = True
    persist()
    require(await session.acquisition(True) == (0, b''), 'Original acquisition resume refused')
    await asyncio.sleep(7)
    state = await session.debug()
    require(state['state'] in (6, 7) and state['error'] == 0, 'Original telemetry did not resume')
    record[label] = state
    persist()


async def stop(session, record, label, persist):
    phase = record.setdefault('stop_phases', {}).setdefault(label, {})
    await common.stop_recording(session, phase, persist)


async def program(session, mode, record, persist):
    await common.ready(session)
    require((await session.debug())['state'] == 0, 'Idle owned collector before fixed TLS program')
    require(await provision.io.read_closed(session, profile.collector.COMMAND_PATH, len(PROGRAMS[mode])) == PROGRAMS[mode],
            'Fixed TLS program bytes differ')
    provision.login.trace.durable_claim(PRIVATE / (mode + '-attempt.json'), dict(
        scope='One fixed native collector program: ' + mode, plan_sha256=sha256(PLAN.read_bytes()).hexdigest()))
    record[mode + '_sent'] = True
    persist()
    require(await session.acquisition(True) == (0, b''), 'Fixed TLS program start refused')
    await asyncio.sleep(7)
    record[mode + '_idle_after'] = await common.idle(session)
    persist()


def plan_data():
    connection.live_witness()
    read = workers.PRIVATE / 'paused-state-20261120/result.json'
    captured = json.loads(read.read_bytes())
    require(captured['error'] == 'RuntimeError: Unexpected or repeated listing path'
            and captured['public_logout_verified'] and captured['close_verified']
            and len(captured['blocks']) == 128 and captured['service_role_verified'],
            'Fresh exact-image diagnostic and public cleanup required')
    image = workers.patch.build(workers.before.read_bytes())
    provision.login.read.verifier.check_blocks(captured['blocks'], image)
    require(captured['native'][4]['operation'] == [5092, 8]
            and decode_tls(captured['native'][4]['result'], bytes.fromhex(captured['native'][4]['reply'])),
            'Live TLS-on blocker must be observed')
    checks = PRIVATE / 'checks.txt'
    text = checks.read_text().replace('\r\n', '\n')
    require('Ran 6 tests' in text and '\nOK\n' in text and 'FAILED' not in text, 'Fixed profile/gateway/cleanup checks required')
    return dict(image_sha256=sha256(image).hexdigest(),
        sources={name: sha256((ROOT / name).read_bytes()).hexdigest() for name in SOURCES},
        proofs={str(path.relative_to(ROOT.parent)).replace('\\', '/'): sha256(path.read_bytes()).hexdigest()
                for path in (read, checks, connection.installed.host.PRIVATE / 'reviewed-restore-plan.json')},
        network=connection.NETWORK, peer=connection.PEER,
        profile_sha256={mode: sha256(raw).hexdigest() for mode, raw in PROGRAMS.items()},
        reference=connection.reference(), scope=__doc__)


async def execute(record):
    login = provision.login
    image = workers.patch.build(workers.before.read_bytes())
    persist = lambda: save(PRIVATE / 'result.json', record)
    allowance = ExistingPythonAllowance(PRIVATE / 'firewall', connection.NETWORK)
    server = connection.tcp.Server(PRIVATE, connection.NETWORK['bind'], connection.NETWORK['port'],
        connection.PEER, connection.reference(), login.service_key(login.KEY_SOURCE))
    server.seconds = 150
    connection.tcp.read_saved = connection.held_read
    thread = threading.Thread(target=server.serve, daemon=True)
    await allowance.start()
    try:
        async with login.read.BleakClient(login.read.BLEDevice(login.read.address(), 'AM440 iQ', None), timeout=12, pair=False,
                winrt={'use_cached_services': False, 'address_type': 'public'}) as client:
            session = Session(client, record, persist)
            await client.start_notify(login.read.READ, session.receive)
            current = ORIGINAL
            try:
                await asyncio.sleep(5)
                await login.authenticate_fixed(session, PRIVATE, record, persist, image, login.service_key(login.KEY_SOURCE),
                    claim=PRIVATE / 'authentication-attempt.json', plan_digest=sha256(PLAN.read_bytes()).hexdigest(), required_pin=False)
                await common.ready(session)
                require(await tls(session), 'Initial TLS-on preimage required')
                require(await common.socket_state(session) == 0
                        and await session.rpc((5090, 2), b'\1') == (0, b'\1'), 'Unused test socket/backend required')
                record['host_before'] = (await common.backend_host(session)).hex()
                expected = provision.workers.records()
                expected[8] = provision.profile.channel_record()
                await provision.snapshot(session, expected, record, 'records_before', persist)
                require(await provision.io.read_closed(session, profile.collector.COMMAND_PATH, len(ORIGINAL)) == ORIGINAL,
                        'Exact original telemetry profile required')
                with (PRIVATE / 'original-profile.jbor').open('xb') as out:
                    out.write(ORIGINAL); out.flush(); os.fsync(out.fileno())
                thread.start()
                require(await asyncio.to_thread(server.ready.wait, 10) and not server.error, 'Local test listener unavailable')
                try:
                    await stop(session, record, 'before_probe', persist)
                    await replace(session, ORIGINAL, PROGRAMS['tls_off'], record, 'tls_off', persist)
                    current = PROGRAMS['tls_off']
                    await program(session, 'tls_off', record, persist)
                    require(not await tls(session), 'Temporary TLS-off was not observed')
                    record['tls_off_verified'] = True
                    await replace(session, current, ORIGINAL, record, 'original_before_probe', persist)
                    current = ORIGINAL
                    await start_original(session, record, 'probe_recording', persist)
                    for _ in range(70):
                        if await asyncio.to_thread(server.finished.wait, 2): break
                        await login.read.keep_awake(session)
                    record['wifi_error'] = server.error
                    record['wifi_finished'] = server.finished.is_set()
                    persist()
                finally:
                    server.stop.set()
                    if thread.ident is not None: await asyncio.to_thread(thread.join, 2)
                    # Cleanup has its own fixed programs and claims; it never
                    # repeats a failed connect or TLS-off program.
                    await stop(session, record, 'before_cleanup', persist)
                    if current != ORIGINAL:
                        await replace(session, current, ORIGINAL, record, 'normalize_before_cleanup', persist)
                        current = ORIGINAL
                    if await common.socket_state(session) != 0:
                        await replace(session, ORIGINAL, PROGRAMS['disconnect'], record, 'disconnect', persist)
                        current = PROGRAMS['disconnect']
                        await program(session, 'disconnect', record, persist)
                        for _ in range(20):
                            if await common.socket_state(session) == 0: break
                            await asyncio.sleep(.5)
                        require(await common.socket_state(session) == 0, 'Owned socket disconnect not confirmed')
                        await replace(session, current, ORIGINAL, record, 'original_after_disconnect', persist)
                        current = ORIGINAL
                    record['socket_disconnected_verified'] = True
                    if not await tls(session):
                        await replace(session, ORIGINAL, PROGRAMS['tls_on'], record, 'tls_on', persist)
                        current = PROGRAMS['tls_on']
                        await program(session, 'tls_on', record, persist)
                        require(await tls(session), 'Original TLS-on state not restored')
                        await replace(session, current, ORIGINAL, record, 'original_after_tls_restore', persist)
                        current = ORIGINAL
                    record['tls_on_restored_verified'] = True
                    require(await common.backend_host(session) == bytes.fromhex(record['host_before']), 'Configured vendor host changed')
                    await provision.snapshot(session, expected, record, 'records_after', persist)
                    await start_original(session, record, 'final_recording', persist)
                    record['profile_and_records_restored_verified'] = True
                record['status'] = ('TLS_DIAGNOSTIC_COPY_AND_EXACT_CLEANUP_VERIFIED'
                    if record.get('wifi_finished') and not record.get('wifi_error') else 'TLS_DIAGNOSTIC_NO_COPY_EXACT_CLEANUP_VERIFIED')
            finally:
                if session.signature_sent:
                    await session.service(4664, 15)
                    require(await session.service(4664, 0) == b'\0', 'Public logout required')
                    record['public_logout_verified'] = True
                await session.close_link()
                record['close_verified'] = 'close_link_response' in session.report
                if client.is_connected: await client.stop_notify(login.read.READ)
                persist()
    finally:
        server.stop.set()
        if thread.ident is not None: await asyncio.to_thread(thread.join, 2)
        await allowance.close()


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    group = cli.add_mutually_exclusive_group()
    group.add_argument('--prepare', action='store_true')
    group.add_argument('--execute', action='store_true')
    args = cli.parse_args(argv)
    if args.prepare:
        data = plan_data()
        with PLAN.open('x') as out: json.dump(data, out, indent=2)
        print('FIXED_TEMPORARY_TLS_DIAGNOSTIC_PREPARED')
        return 0
    if not args.execute:
        print('OFFLINE_FIXED_TLS_DIAGNOSTIC_NO_HARDWARE')
        return 0
    require(json.loads(PLAN.read_bytes()) == plan_data(), 'Fixed TLS diagnostic source/evidence changed')
    require(not (PRIVATE / 'result.json').exists(), 'Diagnostic already attempted; no replay')
    with provision.login.read.NativeOperationGate(threading.Lock(), provision.login.read.ReadOnlyJobs(provision.login.read.APP_PRIVATE / 'observations.sqlite3'),
            provision.login.read.APP_PRIVATE / 'native-activity.lock'):
        record = provision.initial_record()
        record.update(status='TEMPORARY_TLS_DIAGNOSTIC_PENDING', firmware_writes=0, movement_commands=0, pin_requests=0,
                      secure_transport_qualified=False)
        try:
            asyncio.run(asyncio.wait_for(execute(record), 540))
            code = 0 if record['status'] == 'TLS_DIAGNOSTIC_COPY_AND_EXACT_CLEANUP_VERIFIED' else 1
        except Exception as error:
            record.update(status='TEMPORARY_TLS_DIAGNOSTIC_STOPPED_NO_RETRY', error=type(error).__name__ + ': ' + str(error))
            code = 1
        save(PRIVATE / 'result.json', record)
        print(json.dumps({k: record.get(k) for k in ('status', 'error', 'wifi_error', 'tls_on_restored_verified',
            'profile_and_records_restored_verified', 'public_logout_verified', 'close_verified')}))
        return code


if __name__ == '__main__':
    raise SystemExit(main())
