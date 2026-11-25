"""Five-second native protocol log capture on the exact baseline.

One public EnableLogging(true), then one EnableLogging(false), with no level
change, counter clear, authentication, file RPC, firmware, restart or motion.
"""
import argparse
import asyncio
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import struct
import threading

import read_native_logging as read
from ble_status import frame, valid_frame

PRIVATE = read.ROOT/'private/protocol-log-capture-20261115'
CONTROL, MAX_BYTES, MAX_FRAMES, SECONDS = (4550, 0), 65536, 512, 5
require = read.require


def audit():
    image = read.audit()
    body = json.loads(read.archive.MODEL.read_text())['body']
    method, = [m for m in body['methods'] if m['family'] == 'Log' and m['command'] == 'EnableLogging']
    require(method['inParams'] == [{'name': 'enable', 'type': 'bool'}] and not method['outParams']
            and 'IAUTHENTICAITON_LEVEL_NONE' in method['loginLevels'], 'Public boolean logging control required')
    event, = [e for e in body['events'] if e['family'] == 'Log' and e['name'] == 'Log']
    require(event['params'] == [{'name': 'log', 'type': 'ascii', 'length': '-1'}]
            and {p['key']: p['value'] for p in event['protocol']} == {'family': '4550', 'eventId': '0'},
            'Fixed native logging event required')
    require(struct.unpack_from('<HHIHH', image, 0x282F4) == (4550, 0, 0x081A88B5, 1, 0),
            'Native enable dispatch differs')
    return image


def log_event(packet, channel):
    require(valid_frame(packet), 'Invalid log frame checksum/length')
    if packet[8] != 1 or packet[10] != 2:
        return None
    require(len(packet) >= 19, 'Short native event')
    family, event, count = struct.unpack_from('<HHH', packet, 11)
    if (family, event) != (4550, 0) or int.from_bytes(packet[4:8], 'little') != channel:
        return None
    body = packet[17:-2]
    require(count == len(body) and 1 <= count <= 240 and body[-1] == 0 and b'\0' not in body[:-1],
            'Fixed terminated native log event required')
    return body[:-1].decode('ascii')


class TapQueue(asyncio.Queue):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner

    def put_nowait(self, item):
        owner = self.owner
        if owner.recording:
            if len(owner.packets) < MAX_FRAMES and owner.byte_count+len(item) <= MAX_BYTES:
                owner.packets.append((datetime.now(timezone.utc).isoformat(), bytes(item)))
                owner.byte_count += len(item)
            else:
                owner.overflow = True
        super().put_nowait(item)


class StreamSession(read.LoggingSession):
    def __init__(self, client):
        super().__init__(client)
        self.allowed.update((CONTROL, value) for value in (b'\0', b'\1'))
        self.control_sent, self.recording, self.overflow = set(), False, False
        self.packets, self.byte_count = [], 0
        self.queue = TapQueue(self)

    def prepare_request(self, packet):
        if packet[8] == 1 and len(packet) >= 20 and packet[10] == 0:
            operation, data = struct.unpack_from('<HH', packet, 12), packet[18:-2]
            if operation == CONTROL:
                require(data in (b'\0', b'\1') and data not in self.control_sent,
                        'Logging enable/disable each permitted once')
                require(data == b'\1' or b'\1' in self.control_sent, 'Cannot disable before owned enable')
                self.control_sent.add(data)
        return super().prepare_request(packet)

    async def control(self, value):
        require(type(value) is bool, 'Boolean logging control required')
        request = frame(self.channel, b'\0\xaf'+struct.pack('<HHH', *CONTROL, 1)+bytes([value]))
        response = await self.exchange(request, lambda p: len(p) >= 21
                                       and p[10:16] == b'\1\xaf'+struct.pack('<HH', *CONTROL))
        require(len(response) == 21 and response[16] == 0 and response[17:19] == b'\0\0',
                'Logging control acknowledgement differs')


async def paired_capture(session, record, persist):
    session.recording = True
    record['enable_claimed'] = True
    persist()
    try:
        await session.control(True)
        record['enable_acknowledged'] = True
        persist()
        await asyncio.sleep(SECONDS)
        require(not session.overflow, 'Bounded log capture overflowed')
    finally:
        record['disable_claimed'] = True
        persist()
        try:
            await session.control(False)
            record['disable_acknowledged'] = True
        finally:
            session.recording = False
            record.update(captured_bytes=session.byte_count, captured_frames=len(session.packets), overflow=session.overflow)
            persist()


async def capture(run, record, image):
    persist = lambda: (run/'result.json').write_text(json.dumps(record, indent=2)+'\n', encoding='utf-8')
    async with read.BleakClient(read.BLEDevice(read.address(), 'AM440 iQ', None), timeout=12, pair=False,
                               winrt={'use_cached_services': False, 'address_type': 'public'}) as client:
        session = StreamSession(client)
        await client.start_notify(read.READ, session.receive)
        try:
            await asyncio.sleep(5)
            await session.read_status('Main', 40, queries=(('node_version', 96, 0), ('serial', 4698, 10)))
            record['identity'] = await read.identity_again(session, read.SERIAL)
            record['before'] = await read.status_snapshot(session)
            read.admit(record['before'], 0)
            for index, offset in enumerate(range(0, 0x200000, 0x4000)):
                if index % 16 == 0:
                    await read.keep_awake(session)
                actual = await read.verifier.read_fingerprint(session, offset)
                require(actual == sha256(image[offset:offset+0x4000]).digest(), 'Exact baseline required')
                record['blocks'].append(dict(offset=offset, sha256=actual.hex()))
            read.verifier.check_blocks(record['blocks'], image)
            record['logging_level'] = await session.logging_getter(read.LEVEL)
            require(record['logging_level'] == 0, 'Existing Debug level required; no level write permitted')
            await paired_capture(session, record, persist)
            record['logging_counters_after'] = await session.logging_getter(read.COUNTERS)
            record['identity_after'] = await read.identity_again(session, read.SERIAL)
            record['after'] = await read.status_snapshot(session)
            read.admit(record['after'], 0)
            logs = [dict(observed_at=when, text=text) for when, packet in session.packets
                    if (text := log_event(packet, session.channel)) is not None]
            (run/'decoded-logs.json').write_text(json.dumps(logs, indent=2)+'\n', encoding='utf-8')
            require(logs and record.get('disable_acknowledged'), 'No verified native logs or logging disable')
            record.update(status='BOUNDED_NATIVE_PROTOCOL_LOGS_CAPTURED_ENABLE_DISABLE_ACKNOWLEDGED', log_events=len(logs))
        finally:
            with (run/'received-frames.bin').open('xb') as stream:
                for _, packet in session.packets:
                    stream.write(packet)
            await session.close_link()
            try:
                await client.stop_notify(read.READ)
            except Exception as error:
                record['notification_cleanup_error'] = type(error).__name__
            record.update(rpc_count=session.rpc_count, link_cleanup_error=session.report.get('close_link_error'))
            persist()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--owner-ready', action='store_true')
    args = parser.parse_args(argv)
    image = audit()
    if not args.execute:
        print('OFFLINE_BOUNDED_PROTOCOL_LOG_CAPTURE_NO_HARDWARE')
        return 0
    require(args.owner_ready, 'Current owner stopped readiness required')
    with read.NativeOperationGate(threading.Lock(), read.ReadOnlyJobs(read.APP_PRIVATE/'observations.sqlite3'), read.APP_PRIVATE/'native-activity.lock'):
        PRIVATE.mkdir(parents=True, exist_ok=True)
        run = PRIVATE/('capture-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
        run.mkdir()
        record = dict(status='BOUNDED_PROTOCOL_CAPTURE_PENDING', blocks=[], duration_seconds=SECONDS,
                      source_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                      baseline_sha256=read.archive.BASE_SHA, enable_claimed=False, disable_claimed=False,
                      counter_clear_sent=False, level_change_sent=False, authentication=False,
                      firmware_actions=0, restart_commands=0, motion_requests=0, automatic_retries=0)
        try:
            asyncio.run(asyncio.wait_for(capture(run, record, image), timeout=100))
            require(not record.get('link_cleanup_error') and not record.get('notification_cleanup_error'),
                    'Protocol capture link cleanup is uncertain')
            code = 0
        except Exception as error:
            record.update(status='BOUNDED_PROTOCOL_CAPTURE_STOPPED_NO_RETRY', error=type(error).__name__+': '+str(error))
            code = 1
        (run/'result.json').write_text(json.dumps(record, indent=2)+'\n', encoding='utf-8')
        print(json.dumps(dict(status=record['status'], run=str(run))))
        return code


if __name__ == '__main__':
    raise SystemExit(main())
