"""One owned, stationary channel 8 recording and closed-log readback."""
import asyncio
import re
import struct
import time

import collector_record_recovery_trial as prior
import decode_collector_capture as decoder
import prepare_collector_recording as patch


require, sha = prior.require, prior.sha
CHANNEL = struct.pack('<I', patch.profile.SLOT)
MARKER = patch.profile.COMMAND_PATH
LOG_DIRECTORY = f'GenericDataCollector/Channel{patch.profile.SLOT}/'
LOG_NAME = re.compile(re.escape(LOG_DIRECTORY) + r'multiChannel_[0-9]{1,10}\.cbor\.gzip\Z')
DEBUG = struct.Struct('<5IBBI64sB')
LOG_LIMIT = 32 * 1024
FILE_OPS = {(4826, n) for n in (2, 3, 4, 5, 7, 11, 12, 13)}


class Session:
    """Mixin for the existing read/settings session's separate recording phase."""

    extra = None

    def prepare_request(self, packet):
        if packet[8] == 1 and packet[10] == 0:
            operation = struct.unpack_from('<HH', packet, 12)
            payload = packet[18:-2]
            if self.extra == (operation, payload):
                require(len(payload) == int.from_bytes(packet[16:18], 'little'), 'Malformed recording request')
                self.extra = None
                return prior.second.first.transaction.prior.access.Session.prepare_request(self, packet)
        return super().prepare_request(packet)

    async def _once(self, operation, payload):
        require(self.extra is None, 'A recording request is already pending')
        self.extra = (operation, payload)
        try:
            reply = await self.get(operation, payload)
            require(self.extra is None, 'Recording request was not transmitted')
            return reply
        finally:
            self.extra = None

    async def trigger(self, operation):
        require(operation in (patch.START, patch.STOP), 'Only the fixed collector controls are allowed')
        return await self._once(operation, CHANNEL)

    async def file(self, minor, payload):
        require((4826, minor) in FILE_OPS, 'Outside the owned file transfer operations')
        return await self._once((4826, minor), payload)


def transaction():
    tx = prior.second.transaction()
    tx.read_exact = prior.read_exact
    return tx


def decode_status(raw):
    require(len(raw) == DEBUG.size, 'Collector debug reply width differs')
    successes, cycles, links, commands, sequence, state, error, handle, path, events = DEBUG.unpack(raw)
    require(0 <= state <= 11 and 0 <= error <= 15 and events == 18 and b'\0' in path,
            'Unknown native collector debug schema')
    return dict(successes=successes, cycles=cycles, links=links, commands=commands, sequence=sequence,
                state=state, error=error, log_handle=handle, path=path.split(b'\0', 1)[0].decode('ascii'))


def verify_log(raw):
    log = decoder.log_records(raw, decoder.model())
    nodes = log['nodes']
    require(len(nodes) == 1 and (nodes[0]['name'], nodes[0]['type'], nodes[0]['swVersionString'])
            == ('Main', 40, decoder.VERSION), 'Owned log node and version differ')
    require(len(log['recordings']) == patch.profile.TIMING[1] and log['summary']['native_sequence_counter_present'] is True
            and not log['summary']['counter_or_clock_breaks'],
            'Owned log needs all 12 consecutive samples')
    expected = {op: width for _, op, _, width in patch.profile.READS}
    times = []
    for row in log['recordings']:
        responses = row['responses']
        require(len(responses) == len(expected), 'A sample lacks the exact eight responses')
        require(all(item['node_index'] == nodes[0]['ni'] and item['section'] == 's' and 'fields' in item
                    for item in responses), 'Unexpected response shape or decode failure')
        observed = {tuple(item['operation']): len(item['raw_hex']) // 2 for item in responses}
        require(observed == expected, 'Owned log command set or response width differs')
        times.append(row['ms_raw'])
    intervals = [end - start for start, end in zip(times, times[1:])]
    require(all(step > 0 for step in intervals), 'Non-increasing native sample clock')
    return dict(samples=len(times), responses_per_sample=len(expected), raw_ms_span=times[-1] - times[0],
                minimum_raw_ms_step=min(intervals), maximum_raw_ms_step=max(intervals), sha256=sha(raw))


def path_arg(path):
    return path.encode('ascii') + b'\0'


async def listing(session, prefix):
    require(prefix in (MARKER, LOG_DIRECTORY), 'Fixed collector listing scope required')
    result, handle = await session.file(11, b'\0' + path_arg(prefix))
    require(result == 0 and len(handle) == 4, 'Collector listing open failed')
    rows = {}
    try:
        for _ in range(16):
            result, data = await session.file(13, handle)
            if (result, data) == (1, b''):
                return rows
            require(result == 0 and len(data) >= 18 and data[-1:] == b'\0', 'Malformed collector listing')
            size, crc, kind, created, modified = struct.unpack_from('<IIBII', data)
            path = data[17:-1].decode('ascii')
            require(path not in rows and path.startswith(prefix), 'Duplicate or unrelated collector path')
            rows[path] = (size, crc, kind, created, modified)
        raise RuntimeError('Collector listing exceeded its bound')
    finally:
        require(await session.file(12, handle) == (0, b''), 'Collector listing close failed')


async def read_closed(session, path, size):
    require((path == MARKER or LOG_NAME.fullmatch(path)) and 0 < size <= LOG_LIMIT,
            'Outside the owned readback scope')
    result, handle = await session.file(2, b'\0\1\0\0\0' + path_arg(path))
    require(result == 0 and len(handle) == 4, 'Collector file read open failed')
    data = bytearray()
    try:
        while len(data) < size:
            count = min(128, size - len(data))
            result, part = await session.file(4, handle + struct.pack('<I', count))
            require(result == 0 and len(part) == count + 4 and part[:4] == struct.pack('<I', count),
                    'Collector file changed or read failed')
            data.extend(part[4:])
        require(await session.file(4, handle + struct.pack('<I', 1)) == (0, bytes(4)), 'Collector file EOF differs')
    finally:
        require(await session.file(3, handle) == (0, b''), 'Collector file close failed')
    return bytes(data)


async def create_marker(session, raw, record, persist):
    require(not await listing(session, MARKER), 'Probe profile already exists')
    record['marker_create_transmission_begun'] = True
    persist()
    result, handle = await session.file(2, b'\0\0\1\1\1' + path_arg(MARKER))
    require(result == 0 and len(handle) == 4, 'Owned marker create unconfirmed')
    try:
        for offset in range(0, len(raw), 128):
            part = raw[offset:offset + 128]
            length = struct.pack('<I', len(part))
            require(await session.file(5, handle + length + part) == (0, length), 'Owned marker write unconfirmed')
    finally:
        require(await session.file(3, handle) == (0, b''), 'Owned marker write close unconfirmed')
    require(await read_closed(session, MARKER, len(raw)) == raw, 'Owned marker readback differs')
    record['marker_verified'] = True
    persist()


async def status(session):
    result, raw = await session.get((5612, 0), CHANNEL)
    require(result == 0, 'Collector debug getter refused')
    value = decode_status(raw)
    require(value['path'] == MARKER, 'Collector debug path differs')
    return value


async def wait_for_log(session, record, persist, keep_awake):
    seen_active = False
    deadline = time.monotonic() + 105
    next_keepalive = time.monotonic() + 25
    while True:
        value = await status(session)
        record.setdefault('samples_of_native_state', []).append(value)
        persist()
        if value['state'] == 0 and (seen_active or value['error']):
            record['collector_idle_after_start'] = True
            persist()
            require(seen_active and value['error'] == 0 and not record.get('stop_transmission_begun'),
                    'Collector returned idle without successful finite acquisition')
            return
        seen_active |= value['state'] != 0
        now = time.monotonic()
        if now >= deadline or (value['error'] and not record.get('stop_transmission_begun')):
            require(value['state'] != 0 and not record.get('stop_transmission_begun'),
                    'Collector state uncertain or stop unconfirmed. Preserve the attempt')
            record['stop_transmission_begun'] = True
            persist()
            require(await session.trigger(patch.STOP) == (0, b''), 'Owned stop reply unconfirmed')
            deadline = time.monotonic() + 20
        if now >= next_keepalive:
            await keep_awake(session)
            next_keepalive = now + 25
        await asyncio.sleep(2)


async def execute(run, record, runner):
    tx = transaction()
    tx.RecordSession = type('OwnedRecordingSession', (Session, tx.RecordSession), {})
    kernel = runner.make_kernel(record)
    spec = runner.bundle('diagnostic', signed=True)
    persist = lambda: prior.second.first.save(run / 'result.json', record)
    raw = patch.contents()
    async with asyncio.timeout(250), tx.link(record, persist) as session:
        await kernel.fingerprint_image(session, spec['target'], record, 'diagnostic_blocks', persist)
        await session.authenticate()
        record['runtime_before'] = await tx.slot_status(session, True)
        require((await status(session))['state'] == 0, 'Idle owned channel required')
        require(not await listing(session, LOG_DIRECTORY), 'Preserve existing channel 8 log files')
        await tx.fresh(kernel, session, record)
        primary = None
        try:
            await create_marker(session, raw, record, persist)
            await tx.fresh(kernel, session, record)
            record['start_transmission_begun'] = True
            persist()
            reply = await session.trigger(patch.START)
            record['start_reply'] = dict(result=reply[0], bytes=len(reply[1]))
            persist()
            if reply == (1, b''):
                # This native refusal has no scheduler post. A fresh Idle
                # read permits owned-file cleanup and exact rollback.
                record['collector_idle_after_start'] = (await status(session))['state'] == 0
                persist()
            require(reply == (0, b''), 'Start response refused or ambiguous')
            print('ONE_CHANNEL8_START_SENT_OBSERVING_RECORDING', flush=True)
            await wait_for_log(session, record, persist, kernel.startup.keep_awake)
            logs = await listing(session, LOG_DIRECTORY)
            require(len(logs) == 1, 'Exactly one new channel 8 log required')
            path, (size, _, kind, _, _) = next(iter(logs.items()))
            require(kind == 0 and LOG_NAME.fullmatch(path), 'Unexpected collector output path')
            log = await read_closed(session, path, size)
            with (run / 'channel8.cbor.gzip').open('xb') as output:
                output.write(log)
            require(await listing(session, LOG_DIRECTORY) == logs, 'Log listing changed during readback')
            record['log'] = verify_log(log)
            record['log']['bytes'] = size
            persist()
        except BaseException as error:
            primary = error
            raise
        finally:
            if record.get('marker_verified') and (not record.get('start_transmission_begun')
                                                  or record.get('collector_idle_after_start')):
                try:
                    require(await read_closed(session, MARKER, len(raw)) == raw, 'Owned marker changed')
                    record['marker_remove_transmission_begun'] = True
                    persist()
                    require(await session.file(7, b'\0' + path_arg(MARKER)) == (0, b''), 'Owned marker removal failed')
                    require(not await listing(session, MARKER), 'Owned marker still present')
                    record['marker_removed'] = True
                except Exception as error:
                    record['marker_cleanup_error'] = type(error).__name__ + ': ' + str(error)
                    if primary is None:
                        raise
                finally:
                    persist()
    require(record['final_login_level'] == 0 and not record.get('connection_cleanup'), 'Final link cleanup differs')
    record['status'] = 'TWELVE_CHANNEL8_SAMPLES_AND_MARKER_REMOVAL_VERIFIED'
    persist()
