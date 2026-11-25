"""Public-only observations after one owned PowerCycle; never repeats it.

Checks exact firmware, one stable minute and bounded saved native logs. Startup
causality is left for review. No credentials, installer, settings or motion.
"""
import argparse
import asyncio
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import struct
import threading
import zlib

from bleak import BleakClient
from bleak.backends.device import BLEDevice
import owner_power_cycle as cycle
from early_restart_logging import LogFiles, LOG
from record_json import save


class PublicSession(cycle.CycleSession):
    def prepare_request(self, packet):
        if packet[8] == 1 and len(packet) >= 20:
            operation = struct.unpack_from('<HH', packet, 12)
            cycle.require(operation in set(cycle.OPS.values()) | {(96, 0), (4698, 10), (4674, 2), (5826, 1)},
                          'Only fixed public getters; no PIN, authentication, cycle or mutation')
        return super().prepare_request(packet)


def selected_logs(rows):
    counts = Counter(row['path'] for row in rows)
    candidates = [row for row in rows if row['type'] == 0 and LOG.fullmatch(row['path']) and row['size'] > 0]
    candidates.sort(key=lambda row: int(LOG.fullmatch(row['path'])[1]), reverse=True)
    selected = candidates[:8]
    cycle.require(selected and all(counts[row['path']] == 1 for row in selected), 'Unique selected saved-log paths required')
    cycle.require(all(0 < row['size'] <= 65536 for row in selected)
                  and sum(row['size'] for row in selected) <= 256 * 1024, 'Saved-log byte bound exceeded')
    return list(reversed(selected))


def closed_text(raw):
    inflater = zlib.decompressobj(16 + zlib.MAX_WBITS)
    text = inflater.decompress(raw, 4 * 1024 * 1024 + 1)
    cycle.require(len(text) <= 4 * 1024 * 1024 and inflater.eof
                  and not inflater.unused_data and not inflater.unconsumed_tail, 'Complete bounded single gzip stream required')
    return text.decode('utf-8', errors='replace')


async def observe(output, record, image):
    persist = lambda: save(output / 'result.json', record)
    device = BLEDevice(cycle.ADDRESS, 'AM440 iQ', None)
    record['hardware_contacted'] = True
    persist()
    async with BleakClient(device, timeout=12, pair=False,
                           winrt={'use_cached_services': False, 'address_type': 'public'}) as client:
        session = PublicSession(client)
        record['transport'] = session.report
        await client.start_notify(cycle.READ, session.receive)
        try:
            await asyncio.sleep(5)
            await cycle.identity(session)
            await session.rpc((4674, 2))
            record['before'] = await cycle.snapshot(session)
            # This is observation, with no installation battery floor.
            cycle.require(record['before']['level'] == 0, 'Public session required')
            record['stable_versions'] = []
            for index in range(12):
                actual = await session.rpc((96, 0))
                cycle.require(actual.rstrip(b'\0') == cycle.VERSION.encode(), 'Main version changed')
                record['stable_versions'].append(cycle.now())
                if index % 3 == 0:
                    await session.rpc((4674, 2))
                persist()
                await asyncio.sleep(5)
            record['blocks'] = []
            await cycle.fingerprints(session, image, record['blocks'], persist)
            record['after'] = await cycle.snapshot(session)
            cycle.require(record['after']['level'] == 0 and record['after']['error'] == 0
                          and record['after']['driver'] == 0 and record['after']['state'] in (2, 5)
                          and record['after']['power'] == 1, 'Awake normal stationary state required')
            cycle.require(record['after']['pin_required'] == record['pin_required_before_cycle'], 'PIN preference changed')
            record['image_and_stable_minute_verified'] = True
            persist()
        finally:
            await session.close_link()
            record['public_image_link_closed'] = 'close_link_response' in session.report
            if client.is_connected:
                await client.stop_notify(cycle.READ)
            persist()
        logs = LogFiles(client)
        record['log_transport'] = logs.report
        await client.start_notify(cycle.READ, logs.receive)
        try:
            await cycle.identity(logs)
            await logs.list_files()
            rows = logs.report['files']
            save(output / 'files-observed.json', rows)
            selected = selected_logs(rows)
            record['downloaded_logs'] = []
            for item in selected:
                path = output / item['path'].replace('/', '__')
                await logs.read_file(item['path'], item['size'], path)
                raw = path.read_bytes()
                text = closed_text(raw)
                record['downloaded_logs'].append(dict(name=item['path'], bytes=len(raw), sha256=sha256(raw).hexdigest(),
                                                     expanded_lines=len(text.splitlines())))
                persist()
            record['status'] = 'POST_CYCLE_IMAGE_AND_SAVED_LOGS_CAPTURED_STARTUP_REVIEW_PENDING'
        finally:
            await logs.close_link()
            record['public_log_link_closed'] = 'close_link_response' in logs.report
            if client.is_connected:
                await client.stop_notify(cycle.READ)
            persist()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--cycle-result', type=Path)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    image = cycle.audit()
    if not args.execute:
        print('OFFLINE_PUBLIC_POST_CYCLE_SCOPE_ONLY_NO_HARDWARE')
        return 0
    source, output = args.cycle_result.resolve(strict=True), args.output.resolve()
    cycle.require(source.is_relative_to(cycle.PRIVATE.resolve()) and output.is_relative_to(cycle.PRIVATE.resolve())
                  and not output.exists(), 'Owned cycle result and new private output required')
    previous = json.loads(source.read_bytes())
    cycle.require(previous['cycle_may_have_been_sent'] and previous['cycle_request_prepared']
                  and previous['source_sha256'] == sha256(Path(cycle.__file__).read_bytes()).hexdigest()
                  and previous['image_sha256'] == cycle.IMAGE_SHA and len(previous['blocks']) == 128
                  and previous['before_cycle']['level'] == 1, 'One owned ordinary Operator cycle required; no replay')
    output.mkdir(parents=True)
    record = dict(status='PUBLIC_POST_CYCLE_PENDING', hardware_contacted=False,
                  cycle_result_sha256=sha256(source.read_bytes()).hexdigest(),
                  source_sha256=sha256(Path(__file__).read_bytes()).hexdigest(), image_sha256=cycle.IMAGE_SHA,
                  pin_required_before_cycle=previous['before_cycle']['pin_required'],
                  firmware_actions=0, cycle_requests=0, file_writes=0, settings_writes=0, pin_requests=0, motion_requests=0,
                  started_at=cycle.now())
    save(output / 'result.json', record)
    try:
        with cycle.NativeOperationGate(threading.Lock(), cycle.ReadOnlyJobs(cycle.APP_PRIVATE / 'observations.sqlite3'),
                                       cycle.APP_PRIVATE / 'native-activity.lock'):
            asyncio.run(asyncio.wait_for(observe(output, record, image), 240))
    except Exception as error:
        record.update(status='PUBLIC_POST_CYCLE_STOPPED_NO_CONTROL_REPLAY', error_type=type(error).__name__)
    record['finished_at'] = cycle.now()
    save(output / 'result.json', record)
    print(json.dumps({key: record.get(key) for key in ('status', 'error_type', 'image_and_stable_minute_verified')}))
    return 0 if record['status'] == 'POST_CYCLE_IMAGE_AND_SAVED_LOGS_CAPTURED_STARTUP_REVIEW_PENDING' else 1


if __name__ == '__main__':
    raise SystemExit(main())
