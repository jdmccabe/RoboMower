"""One normal Service-authorized Pause and native state readback; offline default.

No PIN, Start, error clearing, endpoint edit, firmware operation or forced state.
An acknowledged Pause is not proof of Stopped. Preserve the one-shot claim.
"""
import argparse
import asyncio
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import struct
import sys
import threading

from bleak import BleakClient
from bleak.backends.device import BLEDevice
from ble_status import Session, READ
from ble_service_read import service_key
from ble_tls_trust_test import TrustSession
import capture_firmware_preflight as preflight
from stock_wifi_service_connection import ConnectionSession, PrivatePackets, require, SERIAL
from stock_wifi_service_probe import APP_PRIVATE, ReadOnlyJobs, PYTHON
from app.server.native_lease import NativeOperationGate

ROOT = Path(__file__).resolve().parent
PRIVATE = ROOT/'private/native-pause-20261114'
PAUSE = (4586, 5)
ROW = {'key':'pause', 'name':'MowerApp.Pause', 'operation':list(PAUSE),
       'arguments_hex':'', 'inputs':[], 'outputs':[]}


def now():
    return datetime.now(timezone.utc).isoformat()


def audit_model():
    raw = preflight.MODEL.read_bytes()
    require(sha256(raw).hexdigest() == preflight.definitions()['metadata_sha256'], 'Exact native metadata required')
    methods = json.loads(raw)['body']['methods']
    rows = [r for r in methods if (r['family'], r['command']) == ('MowerApp', 'Pause')]
    require(len(rows) == 1, 'Exact native Pause declaration required')
    row = rows[0]
    wire = {v['key']:v['value'] for v in row['protocol']}
    require(not row['inParams'] and not row['outParams'] and
            'IAUTHENTICATION_LEVEL_SERVICE' in row['loginLevels'] and
            (int(wire['msgType']), int(wire['subCmd'])) == PAUSE, 'Native Pause ABI or access differs')


class PauseSession(preflight.PreflightSession):
    def __init__(self, client):
        super().__init__(client)
        self.allowed = {(tuple(r['operation']), b'') for r in preflight.definitions()['methods']}
        self.allowed.update((op, b'') for op in preflight.IDENTITY)
        self.authenticating = self.auth_started = self.pause_armed = False
        self.counts = {}
        for key in ('sent_packets', 'received_chunks'):
            self.report[key] = PrivatePackets(self)

    def prepare_request(self, packet):
        if packet[8] == 1:
            require(len(packet) >= 20 and packet[10] == 0, 'Expected native request')
            op, data = struct.unpack_from('<HH', packet, 12), packet[18:-2]
            require(len(data) == int.from_bytes(packet[16:18], 'little'), 'Native request length differs')
            dynamic = {(4664, 10):data == b'\2', (4664, 11):len(data) == 256,
                       PAUSE:not data and self.pause_armed}
            require((op, data) in self.allowed or op in ((4664, 15), (4664, 22)) and not data
                    or dynamic.get(op, False), 'Outside fixed Pause/read/auth scope')
            if op in (PAUSE, (4664, 10), (4664, 11), (4664, 15)):
                require(self.counts.get(op, 0) == 0, 'One-shot native command/authentication cannot be replayed')
            self.counts[op] = self.counts.get(op, 0)+1
            require(sum(self.counts.values()) <= 100, 'Native Pause RPC budget exceeded')
        else:
            require(packet[10:11] in (b'\x14', b'\x08', b'\x02'), 'Only link setup/close permitted')
        return Session.prepare_request(self, packet)

    async def service(self, major, minor, data=b''):
        require((major, minor) in {(4664, n) for n in (0, 10, 11, 15, 22)}, 'Only service authentication helpers permitted')
        return await TrustSession.service(self, major, minor, data)

    authenticate_service = ConnectionSession.authenticate_service


def values(snapshot):
    result = {}
    require(len(snapshot['queries']) == len(preflight.definitions()['methods']), 'Complete native snapshot required')
    for row, declaration in zip(snapshot['queries'], preflight.definitions()['methods'], strict=True):
        gate = declaration['gate']
        value = (row.get('values') or {}).get(gate['field'], {}).get('value')
        expected = bool if declaration['outputs'][0][1] == 'bool' else int
        require(row['name'] == declaration['name'] and row['result'] == 0 and type(value) is expected,
                'Native status type/result differs')
        result[gate['id']] = value
    return result


def admit(snapshot, login):
    state = values(snapshot)
    for row in preflight.definitions()['methods']:
        gate, value = row['gate'], state[row['gate']['id']]
        if gate['id'] == 'state': require(value in (2, 5, 6), 'Unexpected mower state before normal Pause')
        elif gate['id'] == 'driver': require(value in (0, 1), 'Unexpected driver owner')
        elif gate['id'] == 'operator': continue
        elif gate['id'] == 'battery': require(0 <= value <= 100, 'Invalid battery value')
        else: require(value == (login if gate['id'] == 'login' else gate['equals']), 'Pause precondition failed: '+gate['id'])
    return state


async def pause(record, persist):
    entry = json.loads((APP_PRIVATE/'ble-locations.json').read_text())['devices'][str(SERIAL)]
    require(entry['version'] == preflight.VERSION, 'Configured Main version differs')
    async with BleakClient(BLEDevice(entry['address'], 'Automower', None), timeout=12, pair=False,
                           winrt={'use_cached_services':False, 'address_type':'public'}) as client:
        session = PauseSession(client)
        record['transport'] = session.report
        await client.start_notify(READ, session.receive)
        primary = None
        try:
            await asyncio.sleep(5)
            await session.read_status('Main', 40, queries=(('node_version',96,0),('serial',4698,10)))
            record['identity'] = await preflight.identity_again(session, SERIAL)
            record['before'] = await preflight.status_snapshot(session)
            state = admit(record['before'], 0)
            if (state['state'], state['driver']) == (2, 0):
                record['status'] = 'ALREADY_NATIVE_STOPPED_NO_PAUSE_SENT'
                return
            await session.authenticate_service(service_key(ROOT/'private/tif-decompiled/TifBase.Robotics.MowerInterface.G4/Security.cs'))
            record['immediate_before_pause'] = await preflight.status_snapshot(session)
            admit(record['immediate_before_pause'], 2)
            record['pause_may_have_been_sent'] = True
            persist()
            session.pause_armed = True
            try: answer = await session.getter(ROW)
            finally: session.pause_armed = False
            record['pause_response'] = answer
            require(answer['result'] == 0 and answer['values'] == {}, 'Normal native Pause rejected')
            record['after'] = []
            for delay in (0.2, 1, 2):
                await asyncio.sleep(delay)
                record['after'].append(await preflight.status_snapshot(session))
                persist()
            latest = values(record['after'][-1])
            record['status'] = ('NATIVE_PAUSE_CONFIRMED_STOPPED' if (latest['state'],latest['driver']) == (2,0)
                                else 'NATIVE_PAUSE_CONFIRMED_PAUSED' if (latest['state'],latest['driver']) == (5,0)
                                else 'NATIVE_PAUSE_ACKNOWLEDGED_STOP_NOT_ESTABLISHED')
        except BaseException as error:
            primary = error
            raise
        finally:
            try:
                level = await session.service(4664, 0)
                require(level in (b'\0', b'\2'), 'Unexpected cleanup login')
                if level == b'\2':
                    require(session.auth_started, 'Unowned service session')
                    await session.service(4664, 15)
                record['final_login_level'] = (await session.service(4664, 0)).hex()
                require(record['final_login_level'] == '00', 'Public logout not verified')
            except Exception as error:
                record['cleanup_error'] = type(error).__name__+': '+str(error)
                if primary is None: raise
            finally:
                try: await session.close_link()
                finally: await client.stop_notify(READ); persist()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute', action='store_true')
    args = parser.parse_args(argv)
    audit_model()
    if not args.execute:
        print('OFFLINE_NATIVE_PAUSE_ABI_VALIDATED_NO_ACTION')
        return 0
    require(Path(sys.executable).resolve() == PYTHON.resolve(), 'Fixed BLE interpreter required')
    PRIVATE.mkdir(exist_ok=True)
    path = PRIVATE/'attempt.json'
    record = {'status':'PREPARED_ONE_NATIVE_PAUSE', 'started_at':now(), 'operator_pin_requests_sent':0,
              'pause_may_have_been_sent':False, 'scope':'One normal Pause, readback and logout. No state forcing, start, firmware or endpoint edit.'}
    def persist():
        temporary = path.with_suffix('.tmp')
        temporary.write_text(json.dumps(record, indent=2), encoding='utf-8')
        temporary.replace(path)
    gate = NativeOperationGate(threading.Lock(), ReadOnlyJobs(APP_PRIVATE/'observations.sqlite3'), APP_PRIVATE/'native-activity.lock')
    with gate:
        import os
        with path.open('x', encoding='utf-8') as stream:
            json.dump(record, stream, indent=2); stream.flush(); os.fsync(stream.fileno())
        try: asyncio.run(asyncio.wait_for(pause(record, persist), timeout=75)); code = 0
        except Exception as error:
            record.update(status='NATIVE_PAUSE_STOPPED_NO_RETRY', error=type(error).__name__+': '+str(error)); code = 1
        record['finished_at'] = now(); persist()
    print(json.dumps({'status':record['status'], 'output':str(path), 'error':record.get('error')}))
    return code


if __name__ == '__main__':
    raise SystemExit(main())
