"""Measure early Main-log attachment on one existing BLE transport.

No restart or firmware action. Verify the exact baseline first, close that
logical Main link, then identify a fresh Main link and enable logging promptly.
The shared framing parser survives the logical-link change.
"""
import argparse
import asyncio
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import struct
import threading
import time

import capture_protocol_logging as logs
from ble_status import Session

read, require = logs.read, logs.require
PRIVATE = read.ROOT/'private/early-protocol-logging-20261115'


class SilentList(list):
    def append(self, _item):
        pass


class Dispatch:
    def __init__(self, hub):
        self.hub = hub

    def put_nowait(self, packet):
        hub = self.hub
        channel = int.from_bytes(packet[4:8], 'little')
        if channel == 0:
            # A Connect response carries its assigned channel. Do not deliver
            # a delayed old Connect response to a newer logical link.
            target = (hub.sessions.get(int.from_bytes(packet[11:15], 'little'))
                      if len(packet) == 17 and packet[10] == 0x15 else hub.current)
        else:
            target = hub.sessions.get(channel)
        if target is not None:
            target.queue.put_nowait(packet)
        else:
            hub.unrouted_frames += 1


class MainLinks:
    """Reuse the existing byte/frame decoder; only demultiplex valid frames."""
    def __init__(self, client):
        self.client, self.current, self.sessions = client, None, {}
        self.used, self.unrouted_frames = set(), 0
        self.decoder = Session(client)
        self.decoder.report['received_chunks'] = SilentList()
        self.decoder.queue = Dispatch(self)

    def register(self, session):
        require(session.client is self.client and len(self.used) < 8 and session.channel not in self.used,
                'Fresh logical Main link on this transport required')
        self.sessions[session.channel] = self.current = session
        self.used.add(session.channel)

    def receive(self, sender, data):
        self.decoder.receive(sender, data)

    async def close(self, session):
        self.current = session
        await session.close_link()
        require(not session.report.get('close_link_error'), 'Logical Main link close unverified')
        self.sessions.pop(session.channel, None)
        self.current = None


def identity(session):
    rows = session.report['queries']
    require(len(rows) == 2 and all(row['result'] == 0 for row in rows)
            and rows[0].get('text') == read.VERSION and rows[1].get('value') == read.SERIAL
            and rows[1].get('payload_hex') == read.SERIAL.to_bytes(4, 'little').hex(),
            'Exact Main version and owner serial required')


async def baseline(session, record, persist, image):
    await session.read_status('Main', 40, queries=(('node_version', 96, 0), ('serial', 4698, 10)))
    identity(session)
    await read.keep_awake(session)
    record['before'] = await read.status_snapshot(session)
    read.admit(record['before'], 0)
    for index, offset in enumerate(range(0, 0x200000, 0x4000)):
        if index % 16 == 0:
            await read.keep_awake(session)
        actual = await read.verifier.read_fingerprint(session, offset)
        require(actual == sha256(image[offset:offset+0x4000]).digest(), 'Current image differs from baseline')
        record['blocks'].append(dict(offset=offset, sha256=actual.hex()))
    read.verifier.check_blocks(record['blocks'], image)
    persist()


class TimedStream(logs.StreamSession):
    def __init__(self, client, record):
        super().__init__(client)
        self.record = record
        self.attach_started_ns = time.monotonic_ns()

    async def control(self, value):
        await super().control(value)
        if value:
            self.record['enable_ack_elapsed_ms'] = round((time.monotonic_ns()-self.attach_started_ns)/1e6, 3)


async def capture(run, record, image):
    persist = lambda: (run/'result.json').write_text(json.dumps(record, indent=2)+'\n', encoding='utf-8')
    async with read.BleakClient(read.BLEDevice(read.address(), 'AM440 iQ', None), timeout=12, pair=False,
                               winrt={'use_cached_services': False, 'address_type': 'public'}) as client:
        hub = MainLinks(client)
        await client.start_notify(read.READ, hub.receive)
        stream = initial = None
        try:
            # The initial WinRT/radio setup keeps the existing settling delay.
            # Only the later logical Main reattachment is measured without it.
            await asyncio.sleep(5)
            initial = read.LoggingSession(client)
            hub.register(initial)
            await baseline(initial, record, persist, image)
            record['initial_main_link_established'] = 'connect_response' in initial.report
            record['initial_main_query_count'] = len(initial.report['queries'])
            await hub.close(initial)
            initial = None
            stream = TimedStream(client, record)
            hub.register(stream)
            await stream.read_status('Main', 40, queries=(('node_version', 96, 0), ('serial', 4698, 10)))
            identity(stream)
            record['logging_level'] = await stream.logging_getter(read.LEVEL)
            require(record['logging_level'] == 0, 'Existing Debug level required; no level write')
            await logs.paired_capture(stream, record, persist)
            record['logging_counters_after'] = await stream.logging_getter(read.COUNTERS)
            record['identity_after'] = await read.identity_again(stream, read.SERIAL)
            record['after'] = await read.status_snapshot(stream)
            read.admit(record['after'], 0)
            decoded = [dict(observed_at=when, text=text) for when, packet in stream.packets
                       if (text := logs.log_event(packet, stream.channel)) is not None]
            (run/'decoded-logs.json').write_text(json.dumps(decoded, indent=2)+'\n', encoding='utf-8')
            require(decoded and record.get('disable_acknowledged'), 'Log events or disable acknowledgement missing')
            require(record['enable_ack_elapsed_ms'] < 3000, 'Logging attached, but early-attachment timing target missed')
            record.update(status='SAME_BLE_TRANSPORT_EARLY_LOG_ATTACH_VERIFIED', log_events=len(decoded))
        finally:
            if initial is not None:
                record['initial_main_link_established'] = 'connect_response' in initial.report
                record['initial_handshake_reply_received'] = 'handshake_response' in initial.report
                record['initial_main_query_count'] = len(initial.report['queries'])
            if stream is not None:
                with (run/'received-frames.bin').open('xb') as output:
                    for _, packet in stream.packets:
                        output.write(packet)
            for session in (stream, initial):
                if session is not None and session.channel in hub.sessions:
                    try:
                        await hub.close(session)
                    except Exception as error:
                        record.setdefault('cleanup_errors', []).append(type(error).__name__+': '+str(error))
            try:
                await client.stop_notify(read.READ)
            except Exception as error:
                record.setdefault('cleanup_errors', []).append('notify: '+type(error).__name__)
            record.update(logical_links=len(hub.used), unrouted_frames=hub.unrouted_frames,
                          pending_partial_frame_bytes=len(hub.decoder.buffer))
            persist()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--owner-ready', action='store_true')
    args = parser.parse_args(argv)
    image = logs.audit()
    if not args.execute:
        print('OFFLINE_EARLY_LOG_ATTACH_NO_HARDWARE')
        return 0
    require(args.owner_ready, 'Current owner readiness required')
    with read.NativeOperationGate(threading.Lock(), read.ReadOnlyJobs(read.APP_PRIVATE/'observations.sqlite3'), read.APP_PRIVATE/'native-activity.lock'):
        PRIVATE.mkdir(parents=True, exist_ok=True)
        run = PRIVATE/('attach-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
        run.mkdir()
        record = dict(status='EARLY_LOG_ATTACH_PENDING', blocks=[], baseline_sha256=read.archive.BASE_SHA,
                      source_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                      initial_ble_settle_delay_seconds=5, fresh_main_link_settle_delay_seconds=0, authentication=False,
                      restart_commands=0, firmware_actions=0, motion_requests=0)
        try:
            asyncio.run(asyncio.wait_for(capture(run, record, image), timeout=100))
            require(not record.get('cleanup_errors'), 'Early log capture cleanup is uncertain')
            code = 0
        except Exception as error:
            record.update(status='EARLY_LOG_ATTACH_STOPPED_NO_RETRY', error=type(error).__name__+': '+str(error))
            code = 1
        (run/'result.json').write_text(json.dumps(record, indent=2)+'\n', encoding='utf-8')
        print(json.dumps(dict(status=record['status'], run=str(run))))
        return code


if __name__ == '__main__':
    raise SystemExit(main())
