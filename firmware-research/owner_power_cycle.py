"""One ordinary owner-PIN PowerCycle; no package, settings or firmware writes.

Fixed owner mower/image only. Default is an offline contract check. Live
preflight is public-only. Execution reads the PIN from stdin, authenticates as
Operator, and may send exactly one native PowerCycle(3), never replaying it.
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
import time

from bleak import BleakClient
from bleak.backends.device import BLEDevice
from owner_operator_session import OwnerOperatorSession, parse_pin, audit_metadata, ROOT, VERSION, require
from ble_status import READ, frame, valid_frame
from decode_collector_capture import model, method_index, scalar
from record_json import save

sys.path.insert(0, str(ROOT.parent))
from app.server.native_lease import NativeOperationGate
from stock_wifi_service_probe import ReadOnlyJobs, APP_PRIVATE

PRIVATE = ROOT / 'private/owner-power-cycle-20261121'
IMAGE = ROOT / 'private/logging-owner-tls-20261120/packages/diagnostic/target-full.bin'
IMAGE_SHA = '96456a9008ca0c3cd5671cec80e01f01df8e160c3ea88eb766f1e391f0b52a0c'
SERIAL, ADDRESS, CYCLE = 123456789, '02:00:00:00:00:01', (5130, 8)
OPS = {'battery': (4106, 20), 'state': (4586, 2), 'error': (4586, 6),
       'driver': (5000, 25), 'power': (4674, 1), 'fota': (5296, 6),
       'connection': (5296, 7), 'auto_fota': (5296, 31), 'apply': (5296, 38),
       'pin_required': (4736, 1), 'ready': (5296, 27), 'level': (4664, 0)}


def now():
    return datetime.now(timezone.utc).isoformat()


def audit():
    audit_metadata()
    raw = IMAGE.read_bytes()
    require(len(raw) == 0x200000 and sha256(raw).hexdigest() == IMAGE_SHA, 'Exact current image required')
    methods = method_index(model())
    cycle, = methods[CYCLE]
    require((cycle['family'], cycle['command']) == ('SystemPower', 'PowerCycle')
            and cycle['inParams'] == [{'name': 'cycleTime', 'type': 'uint8'}]
            and not cycle['outParams'] and 'IAUTHENTICATION_LEVEL_OPERATOR' in cycle['loginLevels']
            and 'IAUTHENTICAITON_LEVEL_NONE' not in cycle['loginLevels'], 'Ordinary Operator cycle metadata required')
    require(struct.unpack_from('<HHI', raw, 0x2B828) == (*CYCLE, 0x081A6F81), 'Pinned cycle dispatcher required')
    # These unchanged native callers themselves use the raw value3. Its unit
    # is not documented in the metadata; do not label it seconds.
    require(raw[0x530CE:0x530D4] == bytes.fromhex('0320ebf7b8fd')
            and raw[0x5329E:0x532A4] == bytes.fromhex('0320ebf7d0fc'), 'Pinned native cycle3 callers required')
    for op in OPS.values():
        row, = methods[op]
        require(not row['inParams'] and len(row['outParams']) == 1
                and 'IAUTHENTICAITON_LEVEL_NONE' in row['loginLevels'], 'Fixed public readiness getter required')
    return raw


def admit(values, role):
    require(set(values) == set(OPS), 'Complete current state required')
    require(all(type(v) is int for v in values.values()), 'Typed native state required')
    require(25 <= values['battery'] <= 100 and values['state'] in (2, 5)
            and values['error'] == values['driver'] == 0 and values['power'] == 1
            and values['fota'] == 1 and values['connection'] == 0
            and values['auto_fota'] == values['apply'] == 0 and values['ready'] == 1
            and values['pin_required'] in (0, 1) and values['level'] == role,
            'Awake stationary owner mower and idle FOTA required')


class CycleSession(OwnerOperatorSession):
    def __init__(self, client):
        super().__init__(client)
        self.allowed.update((op, b'') for op in (*OPS.values(), (4674, 2)))
        self.allowed.update(((5826, 1), b'\1\1\0cxu-fw-sha256-' + f'{n:06x}'.encode() + b'\0')
                            for n in range(0, 0x200000, 0x4000))
        self.image_verified = self.operator_verified = self.cycle_sent = False
        self.cycle_until = 0

    def arm_cycle(self, state):
        admit(state, 1)
        require(self.identity_verified and self.image_verified and self.operator_verified
                and self.login_attempted and not self.cycle_sent, 'Verified image and ordinary owner login required')
        self.cycle_until = time.monotonic() + 5

    def prepare_request(self, packet):
        if valid_frame(packet) and packet[8] == 1 and len(packet) >= 20:
            if struct.unpack_from('<HH', packet, 12) == CYCLE:
                require(self.cycle_until >= time.monotonic() and not self.cycle_sent
                        and self.operator_verified and self.image_verified
                        and packet[16:18] == b'\1\0' and packet[18:-2] == b'\3',
                        'Only one freshly armed ordinary PowerCycle3')
                self.cycle_sent = True
                self.allowed.add((CYCLE, b'\3'))
        return super().prepare_request(packet)

    async def rpc(self, op, data=b''):
        require(op != (4664, 4), 'Owner PIN uses the existing redacted exchange')
        request = frame(self.channel, b'\0\xaf' + struct.pack('<HHH', *op, len(data)) + data)
        reply = await self.exchange(request, lambda p: len(p) >= 21
                                    and p[10:16] == b'\1\xaf' + struct.pack('<HH', *op))
        require(len(reply) == 21 + int.from_bytes(reply[17:19], 'little') and reply[16] == 0,
                'Native operation refused or malformed; no retry')
        return reply[19:-2]


async def identity(session):
    await session.read_status('Main', 40, queries=(('node_version', 96, 0), ('serial', 4698, 10)))
    rows = session.report['queries']
    require(len(rows) == 2 and all(r['result'] == 0 for r in rows)
            and rows[0]['text'] == VERSION and rows[1]['value'] == SERIAL, 'Fixed owner identity required')
    session.identity_verified = True


async def snapshot(session):
    metadata = model()
    methods, types = method_index(metadata), {t['name']: t for t in metadata['types']}
    result = {}
    for name, op in OPS.items():
        row, = methods[op]
        _, (_, size), _, _ = scalar(row['outParams'][0]['type'], types)
        body = await session.rpc(op)
        require(len(body) == size, 'Exact readiness width required')
        result[name] = int.from_bytes(body, 'little')
    return result


async def fingerprints(session, image, rows, persist):
    for index, offset in enumerate(range(0, len(image), 0x4000)):
        if index % 16 == 0:
            require(await session.rpc((4674, 2)) == b'', 'Temporary KeepAlive failed')
        body = await session.rpc((5826, 1), b'\1\1\0cxu-fw-sha256-' + f'{offset:06x}'.encode() + b'\0')
        expected = sha256(image[offset:offset + 0x4000]).digest()
        require(body == struct.pack('<I', 32) + expected, 'Current full image differs; no power cycle')
        rows.append(dict(offset=offset, sha256=expected.hex()))
        if len(rows) % 16 == 0:
            persist()
    require(len(rows) == 128, 'Complete image read required')
    session.image_verified = True


async def capture(run, record, image, pin):
    persist = lambda: save(run / 'result.json', record)
    device = BLEDevice(ADDRESS, 'AM440 iQ', None)
    async with BleakClient(device, timeout=12, pair=False,
                           winrt={'use_cached_services': False, 'address_type': 'public'}) as client:
        session = CycleSession(client)
        record['transport'] = session.report
        await client.start_notify(READ, session.receive)
        try:
            await asyncio.sleep(5)
            record['phase'] = 'public_identity_and_state'
            await identity(session)
            await session.rpc((4674, 2))
            record['before'] = await snapshot(session)
            admit(record['before'], 0)
            record['phase'] = 'full_current_image'
            record['blocks'] = []
            await fingerprints(session, image, record['blocks'], persist)
            record['fresh_before_login'] = await snapshot(session)
            admit(record['fresh_before_login'], 0)
            if pin is None:
                record['status'] = 'PUBLIC_OWNER_CYCLE_PREFLIGHT_VERIFIED_NOT_SENT'
                return
            record['phase'] = 'normal_owner_login'
            body = await session.rpc((4664, 22))
            require(len(body) == 16, 'Four owner-attempt counters required')
            record['attempts_before'] = list(struct.unpack('<4I', body))
            session.counter_observed_at = time.monotonic()
            session.arm(pin, record['attempts_before'][3], 0)
            pin = None
            require(await session.enter_pin() == 0, 'Ordinary owner login refused; no retry')
            require(await session.rpc((4664, 0)) == b'\1', 'Operator access required')
            session.operator_verified = True
            record['before_cycle'] = await snapshot(session)
            admit(record['before_cycle'], 1)
            require(record['before_cycle']['pin_required'] == record['before']['pin_required'], 'PIN preference drifted')
            session.arm_cycle(record['before_cycle'])
            with (run / 'cycle-claim.json').open('x', encoding='utf-8') as stream:
                json.dump(dict(operation=list(CYCLE), argument_hex='03', claimed_at=now(), replay_allowed=False), stream)
            record.update(phase='ordinary_owner_power_cycle', cycle_may_have_been_sent=True)
            persist()
            require(await session.rpc(CYCLE, b'\3') == b'', 'Cycle reply malformed; no retry')
            record.update(status='OPERATOR_POWER_CYCLE_ACKNOWLEDGED_OBSERVATION_PENDING', cycle_acknowledged=True)
        finally:
            pin = None
            record['pin_submitted_once'] = session.login_attempted
            record['cycle_request_prepared'] = session.cycle_sent
            if client.is_connected:
                if session.login_attempted:
                    try:
                        require(await session.rpc((4664, 15)) == b'' and await session.rpc((4664, 0)) == b'\0',
                                'Owner logout not verified')
                        record['logout_verified'] = True
                    except Exception as error:
                        record['logout_error_type'] = type(error).__name__
                try:
                    await session.close_link()
                    record['link_close_verified'] = 'close_link_response' in session.report
                except Exception as error:
                    record['close_error_type'] = type(error).__name__
                if client.is_connected:
                    await client.stop_notify(READ)
            persist()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--preflight', action='store_true')
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--run', type=Path)
    args = parser.parse_args()
    image = audit()
    require(not (args.preflight and args.execute), 'Choose public preflight or one owner cycle')
    if not (args.preflight or args.execute):
        print('OFFLINE_NORMAL_OWNER_POWER_CYCLE_CONTRACT_VERIFIED')
        return 0
    require(args.run is not None, 'New private run directory required')
    run = args.run.resolve()
    require(run.is_relative_to(PRIVATE.resolve()) and not run.exists(), 'Preserve all previous attempts')
    pin = parse_pin(sys.stdin.readline(32).rstrip('\r\n')) if args.execute else None
    run.mkdir(parents=True)
    record = dict(status='OWNER_POWER_CYCLE_PENDING', phase='lease', started_at=now(),
                  image_sha256=IMAGE_SHA, source_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                  firmware_actions=0, file_operations=0, settings_writes=0, motion_requests=0,
                  vendor_credentials_used=False, cycle_may_have_been_sent=False)
    save(run / 'result.json', record)
    try:
        with NativeOperationGate(threading.Lock(), ReadOnlyJobs(APP_PRIVATE / 'observations.sqlite3'), APP_PRIVATE / 'native-activity.lock'):
            asyncio.run(asyncio.wait_for(capture(run, record, image, pin), 180))
    except Exception as error:
        record.update(status='OWNER_POWER_CYCLE_STOPPED_NO_REPLAY', error_type=type(error).__name__)
    finally:
        pin = None
        record['finished_at'] = now()
        save(run / 'result.json', record)
    print(json.dumps(dict(status=record['status'], result=str(run / 'result.json'))))
    return 0 if record['status'] in ('PUBLIC_OWNER_CYCLE_PREFLIGHT_VERIFIED_NOT_SENT',
                                    'OPERATOR_POWER_CYCLE_ACKNOWLEDGED_OBSERVATION_PENDING') else 1


if __name__ == '__main__':
    raise SystemExit(main())
