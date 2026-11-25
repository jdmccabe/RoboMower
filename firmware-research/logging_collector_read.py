"""Copy one complete saved telemetry segment and verify durable configuration.

Authenticated, fixed read-only BLE diagnosis. No file writes/removal, collector
control, firmware, settings, restart, Wi-Fi or movement command is permitted.
"""
import argparse
import asyncio
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
import struct
import threading

import logging_collector_transaction as provision
import logging_collector_restart as startup
import logging_collector_capture as decode
from record_json import save

ROOT = provision.ROOT
PRIVATE = provision.workers.PRIVATE / 'first-saved-data'
PLAN, AUTH = PRIVATE / 'plan.json', PRIVATE / 'authentication-attempt.json'
require = provision.require


class Session(provision.Session):
    def prepare_request(self, packet):
        if packet[8] == 1 and len(packet) >= 20:
            op, raw = struct.unpack_from('<HH', packet, 12), packet[18:-2]
            require(op != provision.profile.CONTROL, 'No logging maintenance or settings mutation from this reader')
            if op[0] == 4826:
                require(op[1] in (2, 3, 4, 11, 12, 13), 'Read-only file operations required')
                if op[1] == 2:
                    require(raw.startswith(b'\0\1\0\0\0'), 'Read-only open required')
        return super().prepare_request(packet)

    async def file(self, minor, raw):
        if minor == 11:
            require(self.list_handle is None and raw == b'\0' + provision.LOG_DIRECTORY.encode() + b'\0',
                    'Only fixed channel8 listing')
        elif minor == 2:
            require(self.read_handle is None and self.write_handle is None and raw.startswith(b'\0\1\0\0\0')
                    and raw[-1:] == b'\0', 'Only read-only saved log open')
            path = raw[5:-1].decode('ascii')
            require(provision.LOG.fullmatch(path), 'Only the owned telemetry namespace')
        else:
            require(minor in (3, 4, 12, 13), 'No file write or removal')
            return await super().file(minor, raw)
        code, data = await self.once((4826, minor), raw)
        if code == 0:
            require(len(data) == 4, 'Four-byte read/list handle required')
            if minor == 11:
                self.list_handle = data
            else:
                self.read_handle = data
        return code, data


async def listing(session):
    code, handle = await session.file(11, b'\0' + provision.LOG_DIRECTORY.encode() + b'\0')
    require(code == 0, 'Saved-log listing open refused')
    result = {}
    try:
        for _ in range(128):
            code, data = await session.file(13, handle)
            if (code, data) == (1, b''):
                return result
            require(code == 0 and len(data) >= 18 and data[-1:] == b'\0', 'Complete listing row required')
            path = data[17:-1].decode('ascii')
            require(path.startswith(provision.LOG_DIRECTORY) and path not in result, 'Unexpected or repeated listing path')
            result[path] = struct.unpack_from('<IIBII', data)
        raise RuntimeError('Saved-log listing exceeded128 rows')
    finally:
        require(await session.file(12, handle) == (0, b''), 'Saved-log listing close failed')


def restart_result():
    startup.preparation()
    claims = json.loads(startup.control.RESET_CLAIM.read_bytes())
    run = __import__('pathlib').Path(claims['run']).resolve(strict=True)
    require(run.parent == startup.PRIVATE.resolve(), 'Owned ordinary restart required')
    result = json.loads((run / 'result.json').read_bytes())
    require(result['status'] == 'NORMAL_RESTART_FRESH_PHYSICAL_BLE_IMAGE_AND_STARTUP_VERIFIED'
            and result['auth_counters_unchanged'] and result['last_physical_link_cleanup_verified'],
            'Complete independent ordinary startup required')
    return run


def plan_data():
    run = restart_result()
    names = set(json.loads(startup.PLAN.read_bytes())['sources']) | {
        'logging_collector_read.py', 'test_logging_collector_read.py',
        'logging_collector_capture.py', 'test_logging_collector_capture.py'}
    checks = provision.workers.PRIVATE / 'saved-reader-checks.txt'
    text = checks.read_text().replace('\r\n', '\n')
    require('Ran 3 tests' in text and '\nOK\n' in text and 'FAILED' not in text, 'Fixed saved-reader checks required')
    proofs = (startup.PLAN, run / 'result.json', checks)
    return dict(sources={n: sha256((ROOT / n).read_bytes()).hexdigest() for n in names},
                proofs={p.relative_to(ROOT.parent).as_posix(): sha256(p.read_bytes()).hexdigest() for p in proofs},
                scope='One fresh exact-image Service login, durable12-record/settings and active channel inspection; double-read one owned closed gzip segment, max8KiB, stable listing and byte identity. No file create/write/remove, acquisition control, network, firmware, reset, PIN or movement.')


async def execute(record, image):
    login = provision.login
    persist = lambda: save(PRIVATE / 'result.json', record)
    async with login.read.BleakClient(login.read.BLEDevice(login.read.address(), 'AM440 iQ', None), timeout=12, pair=False,
                                     winrt={'use_cached_services': False, 'address_type': 'public'}) as client:
        session = Session(client, record, persist)
        await client.start_notify(login.read.READ, session.receive)
        try:
            await asyncio.sleep(5)
            await login.authenticate_fixed(session, PRIVATE, record, persist, image, login.service_key(login.KEY_SOURCE),
                claim=AUTH, plan_digest=sha256(PLAN.read_bytes()).hexdigest(), required_pin=False)
            expected = provision.workers.records()
            expected[8] = provision.profile.channel_record()
            await provision.snapshot(session, expected, record, 'durable_records', persist)
            record['collector'] = []
            for op in ((5412, 12), (5412, 19), (5412, 7), (5612, 0)):
                code, data = await session.rpc(op, struct.pack('<I', 8))
                row = dict(operation=list(op), result=code, reply_hex=data.hex())
                record['collector'].append(row)
                persist()
                require(code == 0, 'Native collector getter refused')
                if op == (5612, 0):
                    from collector_acquisition import decode_status
                    record['collector_debug'] = decode_status(data)
                    require(record['collector_debug']['state'] in (6, 7)
                            and record['collector_debug']['error'] == 0, 'Collector is not actively recording without error')
            entries = await listing(session)
            record['listing_before'] = entries
            selected = sorted((int(path.rsplit('_', 1)[1].split('.')[0]), path) for path, row in entries.items()
                              if provision.LOG.fullmatch(path) and row[2] == 0 and 0 < row[0] <= 8192)
            require(selected, 'No closed-size owned telemetry segment available')
            _, path = selected[0]
            size = entries[path][0]
            first = await provision.io.read_closed(session, path, size)
            parsed = decode.decode(first)
            require(parsed['summary']['samples'] >= 2, 'At least two actual saved samples required')
            require((await listing(session)).get(path) == entries[path], 'Saved file listing changed during first read')
            second = await provision.io.read_closed(session, path, size)
            require(second == first and (await listing(session)).get(path) == entries[path], 'Saved file bytes/listing changed during verification')
            with (PRIVATE / 'native-telemetry.cbor.gzip').open('xb') as out:
                out.write(first)
                out.flush()
                os.fsync(out.fileno())
            require((PRIVATE / 'native-telemetry.cbor.gzip').read_bytes() == first, 'Durable PC copy differs')
            save(PRIVATE / 'decoded.json', parsed)
            record['saved_log'] = dict(path=path, bytes=len(first), sha256=sha256(first).hexdigest(),
                                       captured_at=datetime.now(timezone.utc).isoformat(), summary=parsed['summary'])
            record['status'] = 'NATIVE_AUTOSTART_TELEMETRY_SAVED_BYTES_AND_DURABLE_CONFIG_VERIFIED'
        finally:
            if session.signature_sent:
                await session.service(4664, 15)
                require(await session.service(4664, 0) == b'\0', 'Public logout required')
                record['public_logout_verified'] = True
            require(session.read_handle is None and session.write_handle is None and session.list_handle is None,
                    'Owned file/listing handle remains open')
            await session.close_link()
            record['close_verified'] = 'close_link_response' in session.report
            if client.is_connected:
                await client.stop_notify(login.read.READ)
            persist()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument('--prepare', action='store_true')
    actions.add_argument('--execute', action='store_true')
    args = parser.parse_args(argv)
    if args.prepare:
        data = plan_data()
        PRIVATE.mkdir(exist_ok=False)
        with PLAN.open('x') as out:
            json.dump(data, out, indent=2)
        print('FIXED_NATIVE_SAVED_TELEMETRY_READ_PREPARED')
        return 0
    if not args.execute:
        print('OFFLINE_NATIVE_TELEMETRY_SAVED_READER')
        return 0
    require(json.loads(PLAN.read_bytes()) == plan_data() and not AUTH.exists(), 'Fresh fixed saved-file read required; no replay')
    _, image = provision.installation()
    with provision.login.read.NativeOperationGate(threading.Lock(), provision.login.read.ReadOnlyJobs(provision.login.read.APP_PRIVATE / 'observations.sqlite3'),
                                                    provision.login.read.APP_PRIVATE / 'native-activity.lock'):
        record = provision.initial_record()
        record['status'] = 'NATIVE_SAVED_TELEMETRY_READ_PENDING'
        try:
            asyncio.run(asyncio.wait_for(execute(record, image), 300))
            code = 0
        except Exception as error:
            record.update(status='NATIVE_SAVED_TELEMETRY_READ_STOPPED_NO_RETRY', error=type(error).__name__ + ': ' + str(error))
            code = 1
        save(PRIVATE / 'result.json', record)
        print(json.dumps(dict(status=record['status'], error=record.get('error'), saved_log=record.get('saved_log'))))
        return code


if __name__ == '__main__':
    raise SystemExit(main())
