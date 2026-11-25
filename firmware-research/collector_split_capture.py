"""Capture two owned files around a fully closed PC Bluetooth link."""
import asyncio
from datetime import datetime, timezone
import re
import struct
import time

import collector_recording_trial as trial
import collector_single_chain_log as log
from prepare_collector_split import FLUSH


BASE_PATH = b'Configs/RoboMowerSplit'
MARKER = BASE_PATH.decode('ascii') + '.jbor'
SAMPLES, GAP_SECONDS = 24, 30
PROFILE_VALUES = (5000, SAMPLES + 1, 2), BASE_PATH, MARKER
MIN_STEP_MS, MAX_STEP_MS = 4500, 6000
COMPLETE = 'TWO_CHANNEL8_FILES_VERIFIED_ACROSS_PC_DISCONNECT'
base = trial.isolated('collector_acquisition.py', 'split_acquisition_io')
base.MARKER = MARKER
base.LOG_NAME = re.compile(re.escape(base.LOG_DIRECTORY + BASE_PATH.decode('ascii')) + r'_[12]\.cbor\.gzip\Z')
paths = tuple(f'{base.LOG_DIRECTORY}{BASE_PATH.decode("ascii")}_{index}.cbor.gzip' for index in (1, 2))
require = trial.require
transaction = base.transaction


class Session(base.Session):
    async def flush(self):
        return await self._once(FLUSH, base.CHANNEL)

    async def stop_button(self):
        require(await self._once((4464, 5), b'') == (0, b'\1'), 'Physical STOP must still be active')

    async def resources(self):
        result, raw = await self._once((4512, 9), b'')
        require(result == 0 and len(raw) == 12, 'Native scheduler heap reply differs')
        total, free, minimum = struct.unpack('<3I', raw)
        require(total > 0 and 0 <= minimum <= free <= total, 'Invalid scheduler heap counters')
        result, raw = await self.get((4956, 0), b'\0')
        require(result == 0 and len(raw) == 28, 'Native storage capacity reply differs')
        capacity, used, blocks, available, allocated, deleted, error = struct.unpack('<6Ii', raw)
        require(error == 0 and 0 <= used <= capacity and 0 <= available <= blocks, 'Invalid storage counters')
        return dict(heap=dict(total=total, free=free, minimum_ever_free=minimum),
                    storage=dict(total=capacity, used=used, blocks=blocks, free_blocks=available,
                                 allocated_pages=allocated, deleted_pages=deleted))


async def owned_listing(session):
    all_logs = await base.listing(session, base.LOG_DIRECTORY)
    prefix = base.LOG_DIRECTORY + BASE_PATH.decode('ascii') + '_'
    return {path: row for path, row in all_logs.items() if path.startswith(prefix)}


def verify_segment(raw):
    document, _ = log.decoder.gzip_document(raw)
    rows = document.get('recordings') if isinstance(document, dict) else None
    require(isinstance(rows, list) and 2 <= len(rows) <= SAMPLES - 2, 'Invalid split segment size')
    verified = log.verify(raw, len(rows))
    return dict(verified, bytes=len(raw), first_ms=rows[0]['ms'], last_ms=rows[-1]['ms'])


def verify_pair(first, second):
    gap = second['first_ms'] - first['last_ms']
    require(first['samples'] + second['samples'] == SAMPLES, 'Wrong combined sample count')
    least = min(first['minimum_raw_ms_step'], second['minimum_raw_ms_step'], gap)
    most = max(first['maximum_raw_ms_step'], second['maximum_raw_ms_step'], gap)
    require(MIN_STEP_MS <= least <= most <= MAX_STEP_MS, 'Native sample cadence or split boundary differs')
    return dict(samples=SAMPLES, segment_boundary_ms=gap, raw_ms_span=second['last_ms'] - first['first_ms'],
                minimum_step_ms=least, maximum_step_ms=most)


def offline_samples(before, after, disconnect, reconnect):
    require(before['request_started'] <= disconnect <= reconnect <= after['reply_received']
            and reconnect - disconnect >= GAP_SECONDS, 'PC disconnection interval differs')
    per_sample = len(trial.patch.profile.READS)
    new = after['successes'] // per_sample - before['successes'] // per_sample
    before_margin = int((disconnect - before['request_started']) * 1000 // MIN_STEP_MS) + 1
    after_margin = int((after['reply_received'] - reconnect) * 1000 // MIN_STEP_MS) + 1
    return max(0, new - before_margin - after_margin)


async def observe(session, record, persist, label):
    started = time.monotonic()
    value = dict(await base.status(session), request_started=started, reply_received=time.monotonic(), phase=label)
    record.setdefault('samples_of_native_state', []).append(value)
    if value['state'] in (6, 7) or value['successes']:
        record['acquisition_seen_active'] = True
    if value['state'] == 0 and record.get('acquisition_seen_active'):
        record['collector_idle_after_start'] = True
    persist()
    return value


async def wait_active(session, record, persist):
    deadline = time.monotonic() + 48
    while time.monotonic() < deadline:
        value = await observe(session, record, persist, 'before_flush')
        require(value['error'] == 0, 'Collector reported an acquisition error')
        if value['state'] == 7 and value['successes'] >= 40:
            return value
        await asyncio.sleep(1.5)
    raise RuntimeError('Collector did not reach five complete active samples')


async def wait_idle(session, record, persist, keep_awake):
    deadline = record['start_monotonic'] + 158
    next_wake = time.monotonic() + 23
    while True:
        value = await observe(session, record, persist, 'waiting_for_idle')
        if value['state'] == 0 and record.get('acquisition_seen_active'):
            return value
        now = time.monotonic()
        require(now < deadline, 'Finite acquisition did not return to Idle. Preserve the attempt')
        if now >= next_wake:
            await keep_awake(session)
            next_wake = now + 23
        await asyncio.sleep(2)


async def read_segment(session, listing, index, artifact):
    path = paths[index]
    size, crc, kind, created, modified = listing[path]
    require(kind == 0, 'Owned collector entry is not a file')
    data = await base.read_closed(session, path, size)
    with artifact.open('xb') as out:
        out.write(data)
    require((await owned_listing(session)).get(path) == listing[path], 'Segment listing changed during readback')
    return dict(verify_segment(data), path=path, listing=dict(size=size, crc32=crc, type=kind, created=created,
                                                             modified=modified))


async def remove_marker(session, raw, record, persist):
    if not record.get('marker_verified') or (record['start_transmission_begun']
                                              and not record.get('collector_idle_after_start')):
        return
    require(await base.read_closed(session, MARKER, len(raw)) == raw, 'Owned marker changed')
    record['marker_remove_transmission_begun'] = True
    persist()
    require(await session.file(7, b'\0' + base.path_arg(MARKER)) == (0, b''), 'Owned marker removal failed')
    require(not await base.listing(session, MARKER), 'Owned marker still present')
    record['marker_removed'] = True
    persist()


async def execute(run, record, runner):
    tx = transaction()
    tx.RecordSession = type('SplitRecordingSession', (Session, tx.RecordSession), {})
    kernel = runner.make_kernel(record)
    spec = runner.bundle('diagnostic', signed=True)
    persist = lambda: trial.save(run / 'result.json', record)
    raw = trial.patch.contents()
    async with asyncio.timeout(310):
        async with tx.link(record, persist) as session:
            client = session.client
            await kernel.fingerprint_image(session, spec['target'], record, 'diagnostic_blocks', persist)
            await session.authenticate()
            record['runtime_before'] = await tx.slot_status(session, True)
            require((await base.status(session))['state'] == 0, 'Idle owned channel required')
            require(not await owned_listing(session), 'Preserve existing logs in the test namespace')
            record['resources_before'] = await session.resources()
            try:
                await base.create_marker(session, raw, record, persist)
                await session.stop_button()
                await tx.fresh(kernel, session, record)
                await kernel.startup.keep_awake(session)
                record['start_transmission_begun'] = True
                record['start_monotonic'] = time.monotonic()
                persist()
                reply = await session.trigger(trial.patch.START)
                record['start_reply'] = dict(result=reply[0], bytes=len(reply[1]))
                persist()
                if reply == (1, b''):
                    record['collector_idle_after_start'] = (await base.status(session))['state'] == 0
                require(reply == (0, b''), 'Start refused or unconfirmed')
                print('RECORDING_STARTED_ONCE', flush=True)
                await wait_active(session, record, persist)
                require(not await owned_listing(session), 'A segment closed before the requested flush')
                record['resources_active'] = await session.resources()
                await session.stop_button()
                await tx.fresh(kernel, session, record)
                record['flush_transmission_begun'] = True
                persist()
                reply = await session.flush()
                record['flush_reply'] = dict(result=reply[0], bytes=len(reply[1]))
                persist()
                require(reply == (0, b''), 'Active flush refused or unconfirmed')
                deadline = time.monotonic() + 12
                while not (first_listing := await owned_listing(session)):
                    require(time.monotonic() < deadline, 'Active flush did not produce a listed file')
                    await asyncio.sleep(1)
                require(set(first_listing) == {paths[0]}, 'Expected only the first closed file during acquisition')
                record['first'] = await read_segment(session, first_listing, 0, run / 'segment-1.cbor.gzip')
                before = await observe(session, record, persist, 'before_disconnect')
                require(before['state'] == 7 and before['error'] == 0, 'Recording must remain active after flush')
            except Exception:
                # A confirmed finite Start can finish by itself even if the
                # split gate fails. No control request is replayed.
                if record.get('start_reply') == {'result': 0, 'bytes': 0}:
                    await wait_idle(session, record, persist, kernel.startup.keep_awake)
                await remove_marker(session, raw, record, persist)
                raise
        require(not client.is_connected and record.get('final_login_level') == 0
                and not record.get('connection_cleanup') and not record.get('logout_error'),
                'PC Bluetooth did not fully disconnect')
        disconnected = time.monotonic()
        record['disconnect_login_level'] = record.pop('final_login_level')
        record['pc_disconnected_utc'] = datetime.now(timezone.utc).isoformat()
        persist()
        print('FIRST_CLOSED_FILE_VERIFIED_PC_BLUETOOTH_DISCONNECTED', flush=True)
        await asyncio.sleep(GAP_SECONDS)
        reconnect = time.monotonic()
        record['pc_disconnected_seconds'] = round(reconnect - disconnected, 3)
        record['pc_reconnect_started_utc'] = datetime.now(timezone.utc).isoformat()
        persist()
        async with tx.link(record, persist) as session:
            await session.authenticate()
            after = await observe(session, record, persist, 'after_reconnect')
            await kernel.startup.keep_awake(session)
            final = await wait_idle(session, record, persist, kernel.startup.keep_awake)
            try:
                require(after['state'] == 7 and after['error'] == 0 and after['successes'] > before['successes'],
                        'Collector did not advance in Active state across the closed link')
                require(final['error'] == 0 and final['cycles'] == SAMPLES + 1
                        and final['successes'] == SAMPLES * len(trial.patch.profile.READS),
                        'Unexpected final native cycle, response count or error')
                listing = await owned_listing(session)
                require(set(listing) == set(paths) and listing[paths[0]] == first_listing[paths[0]],
                        'Final owned listing must retain the unchanged first file and one additional file')
                record['second'] = await read_segment(session, listing, 1, run / 'segment-2.cbor.gzip')
                require(await owned_listing(session) == listing, 'Final segment listing changed')
                record['combined'] = verify_pair(record['first'], record['second'])
                record['samples_during_disconnect_minimum'] = offline_samples(before, after, disconnected, reconnect)
                require(record['samples_during_disconnect_minimum'] > 0, 'No samples proven within the offline window')
                record['resources_after'] = await session.resources()
            finally:
                await remove_marker(session, raw, record, persist)
    require(record.get('final_login_level') == 0 and not record.get('connection_cleanup')
            and not record.get('logout_error'), 'Final PC link cleanup differs')
    record['status'] = COMPLETE
    persist()
