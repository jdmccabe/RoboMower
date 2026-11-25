"""Fixed public logging diagnostics; no enable, level change, clear or restart.

Offline audit is the default. Physical execution uses the existing native lease,
fresh public readiness and a complete exact-baseline fingerprint check.
"""
import argparse
import asyncio
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import struct
import threading

import prepare_collector_diagnostics as archive
from ble_status import READ, frame
from bleak import BleakClient
from bleak.backends.device import BLEDevice
from capture_firmware_preflight import PreflightSession, identity_again, status_snapshot, VERSION
from paused_wifi_service_connection import admit
from ram_flash_host import keep_awake
import wireless_verifier_host as verifier
from stock_wifi_service_probe import APP_PRIVATE, ReadOnlyJobs, address
from app.server.native_lease import NativeOperationGate

ROOT = Path(__file__).resolve().parent
PRIVATE = ROOT/'private/native-logging-diagnostics-20261115'
SERIAL = 123456789
LEVEL, COUNTERS = (4550, 2), (4550, 3)
FIELDS = ('nIgnoredModuleNotEnabled', 'nIgnoredTooLowLevel', 'nIgnoredFormatFailed',
          'nIgnoredIncorrectSize', 'nIgnoredBufferFull', 'nOverwritten', 'nSuccessful',
          'nSent', 'logBufferUsed', 'logBufferMaxUsed')
LEVEL_BODY, COUNTERS_BODY = 0x08055B3C, 0x08055B42
COUNTERS_RAM, LEVEL_RAM = 0xC06B3B8C, 0xC06AEB6C


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def audit():
    image, raw = archive.BASELINE.read_bytes(), archive.MODEL.read_bytes()
    require(sha256(image).hexdigest() == archive.BASE_SHA and sha256(raw).hexdigest() == archive.MODEL_SHA,
            'Exact baseline and Main112.3 metadata required')
    methods = {row['command']: row for row in json.loads(raw)['body']['methods'] if row['family'] == 'Log'}
    for name, operation in (('GetRoboticsProtocolLogLevel', LEVEL), ('GetDbgInfo', COUNTERS)):
        row = methods[name]
        protocol = {item['key']: int(item['value']) for item in row['protocol']}
        require(not row['inParams'] and 'IAUTHENTICAITON_LEVEL_NONE' in row['loginLevels']
                and (protocol['msgType'], protocol['subCmd']) == operation, 'Public logging metadata differs')
    require([(x['name'], x['type']) for x in methods['GetDbgInfo']['outParams']]
            == [(name, 'uint32') for name in FIELDS], 'Fixed ten-counter layout required')
    require(methods['GetRoboticsProtocolLogLevel']['outParams'] == [{'name': 'level', 'type': 'tILog_Level'}],
            'Fixed log-level layout required')
    require(struct.unpack_from('<I', image, 0x55C24)[0] == COUNTERS_RAM
            and struct.unpack_from('<I', image, 0x55C20)[0]+12 == LEVEL_RAM,
            'Archived native logging literals differ')
    for offset, operation, handler in ((0x2830C, LEVEL, 0x081A88E3),
                                       (0x28318, COUNTERS, 0x081A88FD)):
        require(struct.unpack_from('<HHIHH', image, offset) == (*operation, handler, 0xFFFF, 0),
                'Exact native public logging dispatch differs')
    return image


def decode(operation, body):
    if operation == LEVEL:
        require(len(body) == 1 and body[0] in range(4), 'Native log level is malformed')
        return body[0]
    require(operation == COUNTERS and len(body) == 40, 'Native ten-counter response is malformed')
    return dict(zip(FIELDS, struct.unpack('<10I', body), strict=True))


class LoggingSession(PreflightSession):
    def __init__(self, client):
        super().__init__(client)
        self.allowed.update((op, b'') for op in (LEVEL, COUNTERS))
        self.logging_reads, self.rpc_count = set(), 0

    def prepare_request(self, packet):
        if packet[8] == 1 and len(packet) >= 20 and packet[10] == 0:
            operation, data = struct.unpack_from('<HH', packet, 12), packet[18:-2]
            if operation in (LEVEL, COUNTERS):
                require(not data and operation not in self.logging_reads,
                        'Each fixed logging getter may be sent only once')
                self.logging_reads.add(operation)
            self.rpc_count += 1
            require(self.rpc_count <= 180, 'Logging diagnostic RPC budget exceeded')
        return super().prepare_request(packet)

    async def logging_getter(self, operation):
        require(operation in (LEVEL, COUNTERS), 'Only fixed logging getters allowed')
        request = frame(self.channel, b'\0\xaf'+struct.pack('<HHH', *operation, 0))
        response = await self.exchange(request, lambda p: len(p) >= 21
                                       and p[10:16] == b'\1\xaf'+struct.pack('<HH', *operation))
        require(response[16] == 0 and len(response) == int.from_bytes(response[17:19], 'little')+21,
                'Native logging response result/length differs')
        return decode(operation, response[19:-2])


async def capture(path, record, image):
    persist = lambda: path.write_text(json.dumps(record, indent=2)+'\n', encoding='utf-8')
    async with BleakClient(BLEDevice(address(), 'AM440 iQ', None), timeout=12, pair=False,
                           winrt={'use_cached_services': False, 'address_type': 'public'}) as client:
        session = LoggingSession(client)
        await client.start_notify(READ, session.receive)
        try:
            await asyncio.sleep(5)
            await session.read_status('Main', 40, queries=(('node_version', 96, 0), ('serial', 4698, 10)))
            record['identity'] = await identity_again(session, SERIAL)
            record['before'] = await status_snapshot(session)
            admit(record['before'], 0)
            record['phase'] = 'baseline_fingerprints'
            persist()
            for index, offset in enumerate(range(0, 0x200000, 0x4000)):
                if index % 16 == 0:
                    await keep_awake(session)
                actual = await verifier.read_fingerprint(session, offset)
                require(actual == sha256(image[offset:offset+0x4000]).digest(), 'Current image differs from baseline')
                record['blocks'].append(dict(offset=offset, sha256=actual.hex()))
                if (index+1) % 16 == 0:
                    persist()
            verifier.check_blocks(record['blocks'], image)
            for operation, label in ((LEVEL, 'logging_level'), (COUNTERS, 'logging_counters')):
                record['phase'] = label
                persist()
                record[label] = await session.logging_getter(operation)
                persist()
            record['identity_after'] = await identity_again(session, SERIAL)
            record['after'] = await status_snapshot(session)
            admit(record['after'], 0)
            record.update(status='FIXED_NATIVE_LOG_DIAGNOSTICS_READ_NO_COUNTER_CLEAR_OR_LEVEL_CHANGE', phase='complete')
        finally:
            await session.close_link()
            try:
                await client.stop_notify(READ)
            except Exception as error:
                record['notification_cleanup_error'] = type(error).__name__
            record['rpc_count'] = session.rpc_count
            record['link_cleanup_error'] = session.report.get('close_link_error')
            persist()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--owner-ready', action='store_true')
    args = parser.parse_args(argv)
    image = audit()
    if not args.execute:
        print('OFFLINE_FIXED_LOGGING_GETTERS_AUDITED_NO_HARDWARE')
        return 0
    require(args.owner_ready, 'Current owner readiness required')
    with NativeOperationGate(threading.Lock(), ReadOnlyJobs(APP_PRIVATE/'observations.sqlite3'), APP_PRIVATE/'native-activity.lock'):
        PRIVATE.mkdir(parents=True, exist_ok=True)
        path = PRIVATE/('read-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'.json')
        require(not path.exists(), 'Preserve earlier logging captures')
        record = dict(status='FIXED_LOGGING_READ_PENDING', captured_at=datetime.now(timezone.utc).isoformat(),
                      phase='link', blocks=[], source_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                      image_sha256=archive.BASE_SHA, model_sha256=archive.MODEL_SHA,
                      counter_clear_sent=False, logging_enable_sent=False, logging_level_change_sent=False,
                      authentication=False, firmware_actions=0, motion_requests=0, automatic_retries=0)
        path.write_text(json.dumps(record, indent=2), encoding='utf-8')
        try:
            asyncio.run(asyncio.wait_for(capture(path, record, image), timeout=100))
            require(not record.get('link_cleanup_error') and not record.get('notification_cleanup_error'),
                    'Logging connection cleanup is not verified')
            code = 0
        except Exception as error:
            record.update(status='FIXED_LOGGING_READ_STOPPED_NO_RETRY', error=type(error).__name__+': '+str(error))
            code = 1
        path.write_text(json.dumps(record, indent=2)+'\n', encoding='utf-8')
        print(json.dumps(dict(status=record['status'], result=str(path))))
        return code


if __name__ == '__main__':
    raise SystemExit(main())
