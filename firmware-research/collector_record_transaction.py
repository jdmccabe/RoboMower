"""Fixed channel 8 cache transaction, ordinary restart and durable readback."""
import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import struct

import collector_settings_snapshot_trial as snapshot
import prepare_collector_record_trial as patch
from inert_handoff_host import send_restart_once


prior, require = snapshot.prior, snapshot.require
PROFILE = patch.cas.profile
RESTART = (4562, 0)
LISTING = {(4826, n) for n in (0, 1, 11, 12, 13)}
READS = snapshot.management.ALLOWED | LISTING | {(4664, 8), (4664, 12), (4674, 2)}


def phase_records(records, direction):
    changed = list(records)
    changed[PROFILE.SLOT] = PROFILE.channel_record()
    if direction == patch.cas.APPLY:
        return records, changed
    require(direction == patch.cas.RESTORE, 'Only fixed channel 8 apply and restore are supported')
    return changed, records


class RecordSession(prior.access.Session):
    def __init__(self, client):
        super().__init__(client)
        self.mutation = None
        self.restart = False
        self.auth_attempted = False

    def prepare_request(self, packet):
        if packet[8] == 1 and packet[10] == 0:
            require(len(packet) >= 20, 'Incomplete transaction RPC')
            operation = struct.unpack_from('<HH', packet, 12)
            payload = packet[18:-2]
            require(len(payload) == int.from_bytes(packet[16:18], 'little'), 'Transaction request length differs')
            if operation == patch.OP:
                require(payload == self.mutation, 'Only the claimed channel 8 mutation may run once')
                self.mutation = None
            elif operation == RESTART:
                require(self.restart and not payload, 'Only the verified transaction may restart once')
                self.restart = False
            elif operation == snapshot.snapshot.SETTINGS_READ:
                require(payload in snapshot.snapshot.READ_ARGUMENTS, 'Outside fixed settings reads')
            else:
                require(operation in READS, 'Outside transaction read, authentication and listing operations')
                if operation in snapshot.management.ALLOWED:
                    snapshot.management.audit(operation, payload)
                if operation == (4826, 11):
                    require(payload == b'\0\0', 'Only the complete read-only listing is admitted')
        return super().prepare_request(packet)

    async def get(self, operation, payload=b''):
        body = b'\0\xaf' + struct.pack('<HHH', *operation, len(payload)) + payload
        marker = b'\1\xaf' + struct.pack('<HH', *operation)
        reply = await self.exchange(prior.frame(self.channel, body), lambda p: len(p) >= 21 and p[10:16] == marker)
        require(len(reply) == int.from_bytes(reply[17:19], 'little') + 21, 'Transaction response length differs')
        return reply[16], reply[19:-2]

    async def authenticate(self):
        require(await self.service(4664, 0) == b'\0', 'Fresh unauthenticated link required')
        self.auth_attempted = True
        key_file = snapshot.ROOT / 'private/tif-decompiled/TifBase.Robotics.MowerInterface.G4/Security.cs'
        await self.authenticate_service(snapshot.service_key(key_file))
        require(await self.service(4664, 0) == b'\2', 'Exact service authentication required')


@asynccontextmanager
async def link(record, persist):
    startup = prior.old.accepted.startup
    device = prior.BLEDevice(prior.old.accepted.ADDRESS, 'AM440 iQ', None)
    async with prior.BleakClient(device, timeout=12, pair=False,
                                 winrt={'use_cached_services': False, 'address_type': 'public'}) as client:
        session = RecordSession(client)
        primary = None
        try:
            await client.start_notify(prior.READ, session.receive)
            await asyncio.sleep(5)
            await session.read_status('Main', 40, queries=startup.QUERIES)
            startup.admit(session.report['queries'])
            yield session
        except BaseException as error:
            primary = error
            raise
        finally:
            restarting = record.get('closing_for_restart') and record.get('restart_transmission_begun')
            try:
                if session.auth_attempted and not restarting:
                    level = await session.service(4664, 0)
                    require(level in (b'\0', b'\2'), 'Unexpected link authorization on cleanup')
                    if level == b'\2':
                        await session.service(4664, 15)
                    require(await session.service(4664, 0) == b'\0', 'Service logout failed')
                    record['final_login_level'] = 0
            except Exception as error:
                record['logout_error'] = type(error).__name__ + ': ' + str(error)
                if primary is None:
                    raise
            finally:
                cleanup = {}
                await startup.close(client, session, cleanup)
                if cleanup.get('connection_cleanup'):
                    field = 'restart_link_cleanup' if restarting else 'connection_cleanup'
                    record.setdefault(field, []).extend(cleanup['connection_cleanup'])
                persist()


async def read_exact(session, expected, record, field, persist, *, alternate=None):
    evidence = record[field] = []
    observed = []
    for index, chunks in enumerate(snapshot.snapshot.RECORD_CHUNKS):
        parts = []
        for offset, width in chunks:
            result, raw = await session.get(snapshot.snapshot.SETTINGS_READ, struct.pack('<III', PROFILE.GROUP, offset, width))
            parts.append(snapshot.slice_bytes(result, raw, width))
        value = b''.join(parts)
        observed.append(value)
        evidence.append(dict(index=index, sha256=snapshot.sha(value), matches=value == expected[index]))
        persist()
        if alternate is None:
            require(value == expected[index], 'Cached record differs at index ' + str(index))
    if alternate is not None and observed == alternate:
        for item in evidence:
            item['matches'] = True
        persist()
        return True
    require(observed == expected, 'Cached settings match neither approved state')
    return False


async def slot_status(session, used):
    async def get(operation, payload=b''):
        result, data = await session.get(operation, payload)
        require(result == 0, 'Collector status refused')
        return snapshot.management.decode_reply(operation, data)

    for subcommand in (0, 2, 13, 15):
        require(await get((5412, subcommand)) is True, 'Collector global gate differs')
    index = struct.pack('<I', PROFILE.SLOT)
    require(await get((5412, 11), index) is False, 'Channel 8 is internal')
    actual_used = await get((5412, 12), index)
    require(used is None or actual_used is used, 'Unexpected used status on channel 8')
    state = await get((5412, 19), index)
    require(state['state']['raw'] == 0, 'Channel 8 is not idle')
    if not actual_used:
        return {'used': False, 'idle': True}
    config = await get((5412, 7), index)
    require(config['msRepeatTime'] == PROFILE.TIMING[0] and config['repeatCycles'] == PROFILE.TIMING[1]
            and config['numLogFiles'] == PROFILE.TIMING[2] and config['numChains'] == 1
            and config['enabled'] is True and config['autoStart'] is False and config['removeOldestOutputFile'] is False
            and config['basepathName'] == PROFILE.BASE_PATH.decode('ascii'), 'Runtime channel 8 profile differs')
    return {'used': True, 'idle': True, 'config': config}


async def fresh(kernel, session, record):
    await kernel.fresh_status(session, record)
    read = record['live_queries'][2]['value']
    measured = datetime.fromisoformat(record['power_measurement_utc'])
    require(read >= prior.MIN_BATTERY and 0 <= (datetime.now(timezone.utc) - measured).total_seconds() <= 30,
            'Fresh battery reading at or above 25% required')
    require(record['no_keypad_state_checks'][-1]['login_level'] == 2, 'Service login required immediately before action')


async def execute(run, record, runner, records, direction, *, recovery=False):
    before, after = phase_records(records, direction)
    active_before = direction == patch.cas.RESTORE
    require(not recovery or active_before, 'Recovery can only restore the original record')
    persist = lambda: snapshot.save(run / 'result.json', record)
    spec = runner.bundle('diagnostic', signed=True)
    kernel = runner.make_kernel(record)
    startup = kernel.startup
    async with asyncio.timeout(180), link(record, persist) as session:
        await kernel.fingerprint_image(session, spec['target'], record, 'before_blocks', persist)
        files = await startup.listing(session)
        require(not any(entry['path'].lstrip('/').casefold() == PROFILE.COMMAND_PATH.casefold() for entry in files),
                'The owned command file must be absent during the durability trial')
        baseline = startup.last_log(files)
        require(baseline >= 0, 'Closed startup log baseline required')
        await session.authenticate()
        record['runtime_before'] = await slot_status(session, None if recovery else active_before)
        already_original = await read_exact(session, before, record, 'before_records', persist,
                                           alternate=after if recovery else None)
        record['already_original_before_recovery'] = already_original
        if not already_original:
            await fresh(kernel, session, record)
            payload = patch.arguments(direction)
            session.mutation = payload
            record['mutation_transmission_begun'] = True
            persist()
            require(await session.get(patch.OP, payload) == (0, b''), 'Native mutation refused or malformed')
            record['mutation_acknowledged'] = True
        persist()
        await read_exact(session, after, record, 'cache_after_records', persist)
        await asyncio.sleep(15)
        await fresh(kernel, session, record)
        session.restart = True
        record['closing_for_restart'] = True
        await send_restart_once(session, record, persist)
    print('ONE_RECORD_RESTART_SENT_KEEP_KEYPAD_UNTOUCHED', flush=True)
    await startup.observe(run, baseline, record, persist)
    require(len(record['main_startup_markers']) == 1 and record['stable_version_checks'] >= 12,
            'Unexpected ordinary restart sequence')
    record['closing_for_restart'] = False
    async with asyncio.timeout(100), link(record, persist) as session:
        await kernel.fingerprint_image(session, spec['target'], record, 'after_blocks', persist)
        await prior.access.current(session, record)
        require(record['stopped_state'] in (2, 5) and record['active_error'] == 0 and record['driver_owner'] == 0
                and record['power_mode'] == 1, 'Expected an awake stationary mower after restart')
        await session.authenticate()
        await read_exact(session, after, record, 'durable_after_records', persist)
        record['runtime_after'] = await slot_status(session, not active_before)
    require(record['final_login_level'] == 0 and not record.get('connection_cleanup'), 'Final service logout and link closure required')
    record['status'] = 'CHANNEL8_EXACT_RECORD_PERSISTED_AFTER_ORDINARY_RESTART'
