"""One stopped native TCP probe, owned socket cleanup and profile restore.

Uses the observed native collector role3. Backend host settings are compared
before/after, never written. The listener reads325 historical verified bytes;
this is transport qualification, not autonomous field-log delivery.
"""
import argparse
import asyncio
from hashlib import sha256
import json
import struct
import threading
import time

import logging_collector_transaction as provision
import logging_collector_read as observed
import logging_network_profile as profile
import wifi_saved_collector_log as tcp
from existing_python_firewall import ExistingPythonAllowance
from record_json import save
from ble_status import valid_frame

ROOT = provision.ROOT
PRIVATE = provision.workers.PRIVATE / 'native-network-probe'
PLAN, AUTH = PRIVATE / 'plan.json', PRIVATE / 'authentication-attempt.json'
NETWORK = dict(bind=profile.HOST, port=profile.PORT, client_network='192.168.1.0/24')
PEER = '192.168.50.20'
require = provision.require
ACQUIRE = {(5612, 1), (5612, 2)}
SCALARS = {(4106, 20), (4586, 2), (4586, 6), (5000, 25), (4674, 1), (4664, 0)}
REFERENCE = dict(path='GenericDataCollector/Channel8/Configs/RoboMowerSplit_1.cbor.gzip',
                 bytes=325, sha256='832a38f9bb4d9743284dd60300455f540f7c44e0ec35a3c5452343ecd2d5062d', samples=5)


class Session(provision.Session):
    def prepare_request(self, packet):
        require(valid_frame(packet), 'Valid fixed network-trial frame required')
        if packet[8] == 1 and len(packet) >= 20:
            op, raw = struct.unpack_from('<HH', packet, 12), packet[18:-2]
            if op in ACQUIRE:
                require(self.extra == (op, raw) and raw == struct.pack('<I', 8), 'Only one armed own-channel control')
                self.extra = None
                self.allowed.add((op, raw))
                return provision.login.PreflightSession.prepare_request(self, packet)
            if op in SCALARS and not raw:
                return provision.login.PreflightSession.prepare_request(self, packet)
            require(op not in (profile.CONNECT, profile.DISCONNECT, (5090, 3), provision.profile.CONTROL),
                    'No direct PC network/host/settings mutation')
        return super().prepare_request(packet)

    async def acquisition(self, start):
        return await self.once((5612, 1 if start else 2), struct.pack('<I', 8))

    async def debug(self):
        from collector_acquisition import decode_status
        code, raw = await self.rpc((5612, 0), struct.pack('<I', 8))
        require(code == 0, 'Own collector debug read refused')
        value = decode_status(raw)
        require(value['path'] == provision.profile.COMMAND_PATH, 'Unexpected collector path')
        return value


async def ready(session):
    values = {}
    for op in SCALARS:
        code, raw = await session.rpc(op)
        require(code == 0 and len(raw) in (1, 4), 'Fresh native readiness value required')
        values[op] = int.from_bytes(raw, 'little')
    require(25 <= values[(4106, 20)] <= 100 and values[(4586, 2)] in (2, 5)
            and values[(4586, 6)] == values[(5000, 25)] == 0
            and values[(4674, 1)] == 1 and values[(4664, 0)] == 2,
            'Native power, released stationary state, no error and owned Service role required')


async def idle(session, *, initial=False):
    last = None
    for _ in range(24):
        last = await session.debug()
        if last['state'] == 0:
            return last
        require(last['state'] in range(12), 'Unknown collector state')
        await asyncio.sleep(.5)
    raise RuntimeError('Owned collector has not reached Idle; preserve the state')


async def stop_recording(session, record, persist):
    current = await session.debug()
    record['collector_before_probe'] = current
    if current['state'] != 0:
        require(current['state'] in (6, 7), 'Only an observed active owned collector may be stopped')
        record['recording_stop_sent'] = True
        persist()
        require(await session.acquisition(False) == (0, b''), 'Owned recording stop not acknowledged')
    await idle(session)


async def replace_profile(session, before, after, record, label, persist):
    original = provision.profile.build_config()
    connect, disconnect = profile.build_config(), profile.build_config('disconnect')
    require((before, after) in ((original, connect), (connect, disconnect),
                               (connect, original), (disconnect, original)),
            'Only the fixed probe, cleanup or exact original restoration is available')
    require(await provision.io.read_closed(session, provision.profile.COMMAND_PATH, len(before)) == before,
            'Owned profile preimage changed')
    record.setdefault('profile_writes', {})[label] = dict(started=True, before_sha256=sha256(before).hexdigest(), target_sha256=sha256(after).hexdigest())
    persist()
    code, handle = await session.file(2, b'\0\0\1\1\1' + provision.profile.COMMAND_PATH.encode() + b'\0')
    require(code == 0 and len(handle) == 4, 'Owned profile rewrite open unconfirmed')
    try:
        for offset in range(0, len(after), 128):
            part = after[offset:offset + 128]
            width = struct.pack('<I', len(part))
            require(await session.file(5, handle + width + part) == (0, width), 'Owned profile write acknowledgement differs')
    finally:
        require(await session.file(3, handle) == (0, b''), 'Owned profile rewrite close unconfirmed')
    require(await provision.io.read_closed(session, provision.profile.COMMAND_PATH, len(after)) == after,
            'Owned profile complete readback differs')
    record['profile_writes'][label]['verified'] = True
    persist()


async def run_program(session, content, label, record, persist):
    require((await session.debug())['state'] == 0, 'Idle own channel required before a fixed program')
    require(await provision.io.read_closed(session, provision.profile.COMMAND_PATH, len(content)) == content,
            'Only the verified fixed native program may start')
    await ready(session)
    provision.login.trace.durable_claim(PRIVATE / (label + '-attempt.json'), dict(
        plan_sha256=sha256(PLAN.read_bytes()).hexdigest(), scope='One fixed own-channel start; no replay'))
    record[label + '_start_sent'] = True
    persist()
    require(await session.acquisition(True) == (0, b''), 'Fixed native program start not acknowledged')
    # A Start ACK may precede its scheduler event. Do not mistake initial Idle
    # for completion. Each program includes one native self-stop command.
    await asyncio.sleep(7)
    record[label + '_idle_after'] = await idle(session)
    persist()


async def backend_host(session):
    code, raw = await session.rpc((5090, 4), b'\1')
    require(code == 0 and len(raw) == 102, 'Complete configured backend1 host required')
    return raw


async def socket_state(session):
    code, raw = await session.rpc((5092, 3), struct.pack('<I', 1))
    require(code == 0 and len(raw) == 8 and raw[:4] == struct.pack('<I', 1), 'Exact owned socket state required')
    return int.from_bytes(raw[4:], 'little')


def plan_data():
    observed.restart_result()
    _, image = provision.installation()
    captured = json.loads((observed.PRIVATE / 'result.json').read_bytes())
    parsed = json.loads((observed.PRIVATE / 'decoded.json').read_bytes())
    require(captured['status'] == 'NATIVE_AUTOSTART_TELEMETRY_SAVED_BYTES_AND_DURABLE_CONFIG_VERIFIED'
            and all(row['maintenance']['login_level'] == 3 for row in parsed['samples']), 'Observed real native collector authority3 required')
    checks = provision.workers.PRIVATE / 'network-trial-checks.txt'
    text = checks.read_text().replace('\r\n', '\n')
    require('Ran 5 tests' in text and '\nOK\n' in text and 'FAILED' not in text, 'Fixed network-trial checks required')
    names = set(json.loads(observed.PLAN.read_bytes())['sources']) | {'logging_network_profile.py',
        'test_logging_network_profile.py', 'logging_network_trial.py', 'test_logging_network_trial.py',
        'existing_python_firewall.py', 'wifi_saved_collector_log.py'}
    proofs = (observed.PLAN, observed.PRIVATE / 'result.json', observed.PRIVATE / 'decoded.json', checks)
    return dict(image_sha256=sha256(image).hexdigest(), network=NETWORK, peer=PEER,
        sources={n: sha256((ROOT / n).read_bytes()).hexdigest() for n in names},
        proofs={p.relative_to(ROOT.parent).as_posix(): sha256(p.read_bytes()).hexdigest() for p in proofs},
        profile_sha256={mode: sha256(profile.build_config(mode)).hexdigest() for mode in ('connect', 'disconnect')},
        scope='One native socket1 PC connection through a fixed collector program, which stops itself. Existing firewall only. One historical authenticated325-byte saved-log copy. Owned socket disconnect if necessary, exact original profile restore and recording resume. Configured vendor host must match. No backend-host setter, firmware, PIN, movement or automatic connect retry.')


async def execute(record, image):
    login = provision.login
    persist = lambda: save(PRIVATE / 'result.json', record)
    original, probe, cleanup = provision.profile.build_config(), profile.build_config(), profile.build_config('disconnect')
    allowance = ExistingPythonAllowance(PRIVATE / 'firewall', NETWORK)
    await allowance.start()
    server = tcp.Server(PRIVATE, NETWORK['bind'], NETWORK['port'], PEER, REFERENCE,
                        login.service_key(login.KEY_SOURCE))
    thread = threading.Thread(target=server.serve, daemon=True)
    try:
        async with login.read.BleakClient(login.read.BLEDevice(login.read.address(), 'AM440 iQ', None),
                timeout=12, pair=False,
                winrt={'use_cached_services': False, 'address_type': 'public'}) as client:
            session = Session(client, record, persist)
            await client.start_notify(login.read.READ, session.receive)
            try:
                await asyncio.sleep(5)
                await login.authenticate_fixed(session, PRIVATE, record, persist, image,
                    login.service_key(login.KEY_SOURCE), claim=AUTH,
                    plan_digest=sha256(PLAN.read_bytes()).hexdigest(), required_pin=False)
                await ready(session)
                record['configured_host_before'] = (await backend_host(session)).hex()
                require(await socket_state(session) == 0, 'Socket1 is already in use')
                require(await session.rpc((5090, 2), b'\1') == (0, b'\1'),
                        'Robotics backend already active')
                require(await session.rpc((5092, 0)) == (0, b'\1'), 'Native network not ready')
                require(await session.rpc((5092, 8), struct.pack('<I', 1)) == (0, b'\1\0\0\0\0'),
                        'Socket1 TLS state differs from the qualified private-LAN transport')
                original_records = provision.workers.records()
                original_records[8] = provision.profile.channel_record()
                await provision.snapshot(session, original_records, record, 'records_before', persist)
                require(await provision.io.read_closed(session, provision.profile.COMMAND_PATH, len(original)) == original,
                        'Exact original profile required before stopping it')
                provision.login.trace.durable_claim(PRIVATE / 'profile-transaction.json', dict(
                    original_sha256=sha256(original).hexdigest(), scope='One owned profile probe, cleanup and restoration'))
                with (PRIVATE / 'original-profile.jbor').open('xb') as out:
                    out.write(original)
                    out.flush()
                    import os
                    os.fsync(out.fileno())
                thread.start()
                require(await asyncio.to_thread(server.ready.wait, 10) and not server.error,
                        'Existing-policy listener did not start')
                await stop_recording(session, record, persist)
                await replace_profile(session, original, probe, record, 'probe', persist)
                await run_program(session, probe, 'connect', record, persist)
                # The listener owns one accepted connection and never replays it.
                # Keep Main awake while it finishes its bounded handshake/copy.
                for _ in range(24):
                    if await asyncio.to_thread(server.finished.wait, 2):
                        break
                    await login.read.keep_awake(session)
                server.stop.set()
                await asyncio.to_thread(thread.join, 2)
                record['socket_after_probe'] = await socket_state(session)
                if record['socket_after_probe'] != 0:
                    require(record['socket_after_probe'] in (1, 2), 'Unknown owned socket state')
                    await replace_profile(session, probe, cleanup, record, 'cleanup', persist)
                    await run_program(session, cleanup, 'disconnect', record, persist)
                    current = cleanup
                    for _ in range(20):
                        if await socket_state(session) == 0:
                            break
                        await asyncio.sleep(.5)
                    require(await socket_state(session) == 0, 'Owned socket disconnect not confirmed')
                else:
                    current = probe
                record['socket_disconnected'] = True
                await replace_profile(session, current, original, record, 'restore', persist)
                record['configured_host_after'] = (await backend_host(session)).hex()
                require(record['configured_host_after'] == record['configured_host_before'],
                        'Vendor host setting changed unexpectedly')
                await provision.snapshot(session, original_records, record, 'records_after', persist)
                await ready(session)
                provision.login.trace.durable_claim(PRIVATE / 'recording-resume-attempt.json', dict(
                    scope='One verified original profile restart; not a mower motion command'))
                record['recording_resume_sent'] = True
                persist()
                require(await session.acquisition(True) == (0, b''), 'Original recording restart not acknowledged')
                await asyncio.sleep(7)
                record['collector_restored'] = await session.debug()
                require(record['collector_restored']['state'] in (6, 7)
                        and record['collector_restored']['error'] == 0, 'Restored recording not active')
                record['profile_restored_verified'] = True
                record['wifi_error'] = server.error
                record['status'] = ('NATIVE_TCP_AUTHENTICATED_SAVED_LOG_AND_PROFILE_RESTORE_VERIFIED'
                    if server.finished.is_set() and not server.error else 'NATIVE_TCP_COPY_FAILED_PROFILE_RESTORED')
            finally:
                if session.signature_sent:
                    await session.service(4664, 15)
                    require(await session.service(4664, 0) == b'\0', 'Public logout required')
                    record['public_logout_verified'] = True
                require(session.read_handle is None and session.write_handle is None and session.list_handle is None,
                        'Owned profile handle remains open')
                await session.close_link()
                record['close_verified'] = 'close_link_response' in session.report
                if client.is_connected:
                    await client.stop_notify(login.read.READ)
                persist()
    finally:
        server.stop.set()
        if thread.ident is not None:
            await asyncio.to_thread(thread.join, 2)
        await allowance.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--prepare', action='store_true')
    action.add_argument('--execute', action='store_true')
    args = parser.parse_args(argv)
    if args.prepare:
        plan = plan_data()
        PRIVATE.mkdir(exist_ok=False)
        with PLAN.open('x') as out:
            json.dump(plan, out, indent=2)
        print('FIXED_NATIVE_NETWORK_PROBE_PREPARED')
        return 0
    if not args.execute:
        print('OFFLINE_NATIVE_NETWORK_PROBE_NO_HARDWARE')
        return 0
    require(json.loads(PLAN.read_bytes()) == plan_data() and not AUTH.exists()
            and not (PRIVATE / 'profile-transaction.json').exists(), 'Fresh network trial required; no replay')
    _, image = provision.installation()
    with provision.login.read.NativeOperationGate(threading.Lock(),
            provision.login.read.ReadOnlyJobs(provision.login.read.APP_PRIVATE / 'observations.sqlite3'),
            provision.login.read.APP_PRIVATE / 'native-activity.lock'):
        record = provision.initial_record()
        record['status'] = 'NATIVE_NETWORK_PROBE_PENDING'
        try:
            asyncio.run(asyncio.wait_for(execute(record, image), 300))
            code = 0 if record['status'] == 'NATIVE_TCP_AUTHENTICATED_SAVED_LOG_AND_PROFILE_RESTORE_VERIFIED' else 1
        except Exception as error:
            record.update(status='NATIVE_NETWORK_PROBE_STOPPED_NO_RETRY', error=type(error).__name__ + ': ' + str(error))
            code = 1
        save(PRIVATE / 'result.json', record)
        print(json.dumps(dict(status=record['status'], error=record.get('error'), wifi_error=record.get('wifi_error'),
                              profile_restored=record.get('profile_restored_verified', False))))
        return code


if __name__ == '__main__':
    raise SystemExit(main())
