"""Observe the blocked autonomous connection without another connection attempt.

Temporarily replace only the owned channel8 command file with fixed getters.
Native collection supplies the already observed Advanced role. TLS remains on,
so the installed raw-socket helper cannot connect. Read a closed diagnostic
segment twice, then restore the exact original profile and resume logging.
No firmware, PIN, endpoint, TLS, radio setting, restart or motion write.
"""
import argparse
import asyncio
from copy import deepcopy
from hashlib import sha256
import ipaddress
import json
import os
import struct
import threading

import cbor2
import logging_network_trial as common
import logging_collector_read as observed
import logging_owner_workers as workers
from record_json import save

provision, require = common.provision, common.require
profile = provision.profile
ROOT = workers.ROOT
PRIVATE = ROOT / 'private/logging-socket-snapshot-20261120'
PLAN = PRIVATE / 'plan.json'
READS = (
    ((5092, 12), struct.pack('<I', 1), 'Network.GetAvailable', 5),
    ((5092, 13), struct.pack('<I', 1), 'Network.GetSocketReady', 5),
    ((5092, 3), struct.pack('<I', 1), 'Network.GetState', 8),
    ((5916, 4), b'', 'Wifi.IsReady', 1),
    ((5916, 42), b'', 'Wifi.GetConnectionInfo', 67),
    ((5090, 9), b'\1', 'Backend.GetBackendConnectionInfo', 24),
    ((5090, 18), struct.pack('<I', 1), 'Backend.GetSocketConnectionInfo', 20),
    ((5090, 24), b'', 'Backend.GetAllTemporarilyDisconnected', 1),
)


def commands():
    model = profile.decoder.model()
    index = profile.decoder.method_index(model)
    types = {t['name']: t for t in model['types']}
    rows = []
    for op, raw, name, width in READS:
        method, = index[op]
        require(method['family'] + '.' + method['command'] == name
                and method['command'].startswith(('Get', 'Is')), 'Exact getter ABI required')
        actual = sum(int(p['length']) if p['type'] == 'ascii'
                     else profile.decoder.scalar(p['type'], types)[1][1] for p in method['outParams'])
        input_width = sum(profile.decoder.scalar(p['type'], types)[1][1] for p in method['inParams'])
        require(actual == width and input_width == len(raw), 'Exact getter input/output widths required')
        rows.append(dict(desc=name, msgType=str(op[0]), subCmd=str(op[1]),
                         payload=raw.hex(), expectedRsp=bytes(width).hex()))
    rows.append(profile.commands()[-1])
    return rows


def build_config():
    document = deepcopy(cbor2.loads(profile.build_config()))
    document['nodes'][0]['commands'] = commands()
    return cbor2.dumps(document)


ORIGINAL, DIAGNOSTIC = profile.build_config(), build_config()


class Session(common.Session):
    async def file(self, minor, raw):
        if minor == 11 and raw == b'\0' + provision.LOG_DIRECTORY.encode() + b'\0':
            require(self.list_handle is None, 'No open listing handle')
        elif minor == 2 and raw.startswith(b'\0\1\0\0\0') and raw[-1:] == b'\0':
            path = raw[5:-1].decode('ascii')
            if path == profile.COMMAND_PATH:
                return await super().file(minor, raw)
            require(provision.LOG.fullmatch(path) and self.read_handle is None and self.write_handle is None,
                    'Only owned saved diagnostic log reads')
        else:
            return await super().file(minor, raw)
        code, data = await self.once((4826, minor), raw)
        if code == 0:
            require(len(data) == 4, 'Four-byte native handle required')
            if minor == 11:
                self.list_handle = data
            else:
                self.read_handle = data
        return code, data


async def tls(session):
    code, raw = await session.rpc((5092, 8), struct.pack('<I', 1))
    require(code == 0 and raw == struct.pack('<I?', 1, True), 'TLS must remain on; no connection trial')


async def replace(session, before, after, record, label, persist):
    require((before, after) in ((ORIGINAL, DIAGNOSTIC), (DIAGNOSTIC, ORIGINAL)),
            'Only original/diagnostic profile transitions')
    require((await session.debug())['state'] == 0, 'Idle collector required')
    require(await provision.io.read_closed(session, profile.COMMAND_PATH, len(before)) == before,
            'Exact profile preimage required')
    row = dict(started=True, before_sha256=sha256(before).hexdigest(), after_sha256=sha256(after).hexdigest())
    record.setdefault('profile_writes', {})[label] = row
    persist()
    code, handle = await session.file(2, b'\0\0\1\1\1' + profile.COMMAND_PATH.encode() + b'\0')
    require(code == 0 and len(handle) == 4, 'Fixed profile write open refused')
    try:
        for offset in range(0, len(after), 128):
            part = after[offset:offset + 128]
            width = struct.pack('<I', len(part))
            require(await session.file(5, handle + width + part) == (0, width), 'Profile write acknowledgement differs')
    finally:
        require(await session.file(3, handle) == (0, b''), 'Profile close refused')
    require(await provision.io.read_closed(session, profile.COMMAND_PATH, len(after)) == after,
            'Complete profile readback differs')
    row['verified'] = True
    persist()


async def start(session, content, record, label, persist):
    await common.ready(session)
    await tls(session)
    require((await session.debug())['state'] == 0, 'Idle before owned acquisition')
    require(await provision.io.read_closed(session, profile.COMMAND_PATH, len(content)) == content,
            'Exact acquisition profile required')
    provision.login.trace.durable_claim(PRIVATE / (label + '-attempt.json'), dict(scope=label,
        plan_sha256=sha256(PLAN.read_bytes()).hexdigest()))
    record[label + '_sent'] = True
    persist()
    require(await session.acquisition(True) == (0, b''), 'Owned acquisition start refused')
    await asyncio.sleep(7)
    record[label] = await session.debug()
    require(record[label]['state'] in (6, 7) and record[label]['error'] == 0, 'Collector did not start without error')
    persist()


def decode(raw):
    value = profile.decoder.log_records(raw, profile.decoder.model())
    expected = {tuple(map(int, (c['msgType'], c['subCmd']))): len(bytes.fromhex(c['expectedRsp'])) for c in commands()}
    require(value['nodes'] == [dict(ni=0, name='Main', type=40, swVersionString=profile.decoder.VERSION)],
            'Exact native Main log identity required')
    rows = []
    for sample in value['recordings']:
        responses = {tuple(r['operation']): r for r in sample['responses']}
        require(len(responses) == len(expected) and set(responses) == set(expected), 'Complete diagnostic getter record required')
        require(all(len(bytes.fromhex(responses[op]['raw_hex'])) == width for op, width in expected.items()),
                'Exact diagnostic response widths required')
        row = dict(source_ms_raw=sample['ms_raw'], values={})
        for op, _, name, _ in READS:
            response = responses[op]
            if op == (5916, 42):
                data = bytes.fromhex(response['raw_hex'])
                ipv4 = data[:16].split(b'\0', 1)[0].decode('ascii')
                ipaddress.IPv4Address(ipv4)
                ipv6 = data[16:62].split(b'\0', 1)[0].decode('ascii')
                if ipv6:
                    ipaddress.IPv6Address(ipv6)
                require(all(x in (0, 1) for x in data[63:]), 'Typed PHY booleans required')
                row['values'][name] = dict(ipv4=ipv4, ipv6=ipv6, country_code=data[62], phy=list(data[63:]))
            else:
                require('fields' in response, 'Typed native getter required')
                row['values'][name] = response['fields']
        row['maintenance'] = profile.receipt(bytes.fromhex(responses[profile.CONTROL]['raw_hex']))
        require(row['maintenance']['login_level'] == 3, 'Observed native collector role3 required')
        rows.append(row)
    require(len(rows) >= 2, 'At least two complete native diagnostic records required')
    return dict(schema='robomower-socket-diagnostic-v1', samples=rows,
                telemetry_or_field_credit=False, autonomous_delivery_verified=False)


def plan_data():
    previous = ROOT / 'private/logging-tls-20261120/result.json'
    old = json.loads(previous.read_bytes())
    require(old['status'] == 'TLS_DIAGNOSTIC_NO_COPY_EXACT_CLEANUP_VERIFIED'
            and old['profile_and_records_restored_verified'] and old['public_logout_verified'] and old['close_verified'],
            'Previous diagnostic exact cleanup required')
    image = workers.patch.build(workers.before.read_bytes())
    checks = (PRIVATE / 'checks.txt').read_text().replace('\r\n', '\n')
    require('Ran 4 tests' in checks and '\nOK\n' in checks and 'FAILED' not in checks, 'Four fixed diagnostic checks required')
    sources = ('logging_socket_snapshot.py', 'test_logging_socket_snapshot.py', 'logging_network_trial.py',
        'logging_collector_transaction.py', 'logging_collector_profile.py', 'logging_collector_read.py',
        'service_login_diagnostic.py', 'decode_collector_capture.py', 'record_json.py')
    return dict(scope=__doc__, image_sha256=sha256(image).hexdigest(),
        sources={n: sha256((ROOT / n).read_bytes()).hexdigest() for n in sources},
        previous_sha256=sha256(previous.read_bytes()).hexdigest(),
        original_sha256=sha256(ORIGINAL).hexdigest(), diagnostic_sha256=sha256(DIAGNOSTIC).hexdigest())


async def execute(record):
    login = provision.login
    persist = lambda: save(PRIVATE / 'result.json', record)
    async with login.read.BleakClient(login.read.BLEDevice(login.read.address(), 'AM440 iQ', None), timeout=12,
            pair=False, winrt={'use_cached_services': False, 'address_type': 'public'}) as client:
        session = Session(client, record, persist)
        await client.start_notify(login.read.READ, session.receive)
        current, touched = ORIGINAL, False
        try:
            await asyncio.sleep(5)
            await login.authenticate_fixed(session, PRIVATE, record, persist,
                workers.patch.build(workers.before.read_bytes()), login.service_key(login.KEY_SOURCE),
                claim=PRIVATE / 'authentication-attempt.json', plan_digest=sha256(PLAN.read_bytes()).hexdigest(), required_pin=False)
            await common.ready(session)
            await tls(session)
            host = await common.backend_host(session)
            expected = provision.workers.records()
            expected[8] = profile.channel_record()
            await provision.snapshot(session, expected, record, 'records_before', persist)
            require(await provision.io.read_closed(session, profile.COMMAND_PATH, len(ORIGINAL)) == ORIGINAL,
                    'Exact original profile before stopping')
            with (PRIVATE / 'original-profile.jbor').open('xb') as out:
                out.write(ORIGINAL); out.flush(); os.fsync(out.fileno())
            touched = True
            await common.stop_recording(session, record.setdefault('stop_before', {}), persist)
            before = await observed.listing(session)
            record['listing_before'] = before
            await replace(session, ORIGINAL, DIAGNOSTIC, record, 'diagnostic', persist)
            current = DIAGNOSTIC
            await start(session, DIAGNOSTIC, record, 'diagnostic_recording', persist)
            for _ in range(11):
                await asyncio.sleep(6)
                await common.ready(session)
                await tls(session)
                status = await session.debug()
                require(status['state'] in (6, 7) and status['error'] == 0, 'Native diagnostic collector stopped')
            record['diagnostic_final'] = status
            await common.stop_recording(session, record.setdefault('stop_after', {}), persist)
            after = await observed.listing(session)
            record['listing_after'] = after
            candidates = sorted((int(path.rsplit('_', 1)[1].split('.')[0]), path) for path, row in after.items()
                if provision.LOG.fullmatch(path) and row[2] == 0 and 0 < row[0] <= 8192 and before.get(path) != row)
            require(candidates, 'No new closed diagnostic log')
            record['saved_files'] = []
            for _, path in candidates[-2:]:
                raw = await provision.io.read_closed(session, path, after[path][0])
                require(await provision.io.read_closed(session, path, after[path][0]) == raw, 'Diagnostic bytes changed')
                parsed = decode(raw)
                name = path.rsplit('/', 1)[1]
                with (PRIVATE / name).open('xb') as out:
                    out.write(raw); out.flush(); os.fsync(out.fileno())
                require((PRIVATE / name).read_bytes() == raw, 'Durable PC bytes differ')
                save(PRIVATE / (name + '.json'), parsed)
                record['saved_files'].append(dict(path=path, bytes=len(raw), sha256=sha256(raw).hexdigest(), samples=len(parsed['samples'])))
                persist()
            final = await observed.listing(session)
            require(all(final.get(path) == after[path] for _, path in candidates[-2:]), 'Idle diagnostic listing changed')
            record['diagnostic_copied_verified'] = True
        finally:
            if touched:
                await common.stop_recording(session, record.setdefault('stop_cleanup', {}), persist)
                if current == DIAGNOSTIC:
                    await replace(session, DIAGNOSTIC, ORIGINAL, record, 'restore', persist)
                require(await provision.io.read_closed(session, profile.COMMAND_PATH, len(ORIGINAL)) == ORIGINAL,
                        'Exact original profile cleanup required')
                await provision.snapshot(session, expected, record, 'records_after', persist)
                require(await common.backend_host(session) == host, 'Vendor host changed')
                await tls(session)
                await start(session, ORIGINAL, record, 'original_recording', persist)
                record['profile_settings_host_tls_restored_verified'] = True
            if session.signature_sent:
                await session.service(4664, 15)
                require(await session.service(4664, 0) == b'\0', 'Public logout required')
                record['public_logout_verified'] = True
            require(session.read_handle is session.write_handle is session.list_handle is None, 'Open native handle remains')
            await session.close_link()
            record['close_verified'] = 'close_link_response' in session.report
            if client.is_connected:
                await client.stop_notify(login.read.READ)
            persist()
    record['status'] = 'NATIVE_SOCKET_SNAPSHOT_AND_EXACT_PROFILE_RESTORE_VERIFIED'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--prepare', action='store_true')
    group.add_argument('--execute', action='store_true')
    args = parser.parse_args(argv)
    if args.prepare:
        PRIVATE.mkdir(exist_ok=True)
        with PLAN.open('x') as out:
            json.dump(plan_data(), out, indent=2)
        print('FIXED_SOCKET_SNAPSHOT_PREPARED')
        return 0
    if not args.execute:
        print('OFFLINE_SOCKET_SNAPSHOT_NO_HARDWARE')
        return 0
    require(json.loads(PLAN.read_bytes()) == plan_data() and not (PRIVATE / 'execute-attempt.json').exists(),
            'Fresh fixed socket snapshot required; no replay')
    with provision.login.read.NativeOperationGate(threading.Lock(), provision.login.read.ReadOnlyJobs(
            provision.login.read.APP_PRIVATE / 'observations.sqlite3'), provision.login.read.APP_PRIVATE / 'native-activity.lock'):
        provision.login.trace.durable_claim(PRIVATE / 'execute-attempt.json', dict(scope=__doc__, plan_sha256=sha256(PLAN.read_bytes()).hexdigest()))
        record = provision.initial_record()
        record.update(status='SOCKET_SNAPSHOT_PENDING', firmware_actions=0, movement_commands=0, network_controls=0)
        try:
            asyncio.run(asyncio.wait_for(execute(record), 360))
            code = 0
        except Exception as error:
            record.update(status='SOCKET_SNAPSHOT_STOPPED_NO_REPLAY', error=type(error).__name__ + ': ' + str(error))
            code = 1
        save(PRIVATE / 'result.json', record)
        print(json.dumps({k: record.get(k) for k in ('status', 'error', 'saved_files', 'profile_settings_host_tls_restored_verified', 'public_logout_verified', 'close_verified')}))
        return code


if __name__ == '__main__':
    raise SystemExit(main())
