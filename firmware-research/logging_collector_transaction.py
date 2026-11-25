"""Provision only the fixed channel-8 profile and compare-and-swap record.

No installer, reset, movement, PIN or Wi-Fi command is available here. Native
autostart is verified by a separately owned ordinary restart after this step.
"""
import argparse
import asyncio
from hashlib import sha256
import json
from pathlib import Path
import re
import struct
import threading

import logging_collector_execute as execution
import logging_collector_review as review
import logging_collector_finalization as finalization
import logging_collector_profile as profile
import logging_collector_workers as workers
import read_logging_inventory as inventory
import service_login_diagnostic as login
from ble_status import frame, valid_frame
from record_json import save

ROOT, PRIVATE = workers.ROOT, workers.PRIVATE / 'record-transaction-v2'
PLAN, AUTH, MUTATION = (PRIVATE / n for n in ('plan.json', 'authentication-attempt.json', 'mutation-attempt.json'))
LOG_DIRECTORY = 'GenericDataCollector/Channel8/'
LOG = re.compile(re.escape(LOG_DIRECTORY + profile.BASE_PATH.decode()) + r'_[1-9][0-9]{0,9}\.cbor\.gzip\Z')
require = login.require
FIXED = inventory.FIXED


def fields(raw):
    require(type(raw) is bytes and len(raw) == 84, 'Complete native record required')
    return raw[:1] + raw[4:83]


def installation():
    execution.preparation()
    claim = execution.host.PRIVATE / 'diagnostic-attempt.json'
    run = Path(json.loads(claim.read_text())['run']).resolve(strict=True)
    require(run.parent == execution.host.PRIVATE.resolve(), 'Owned fixed logger installation required')
    # This activation's early battery-zero observation is immutable. Require
    # the separately reviewed complete target/startup and owned retirement.
    finalization.accepted()
    record = json.loads(review.h.REVIEW.read_bytes())
    runner, kernel = execution.host.adapter(run, record)
    spec = kernel.owned(run, record)
    runner.access.verifier.check_blocks(record['after_blocks'], spec['target'])
    require(record['stage_retirement_acknowledged'] and record['final_login_level'] == '00'
            and record['last_closed_login_level'] == '00'
            and spec['after_sha'] == execution.install.DIAG_SHA, 'Accepted logger and retired owned stage required')
    return run, spec['target']


class Session(login.LoginSession):
    exchange_limit = 640

    def __init__(self, client, record, persist):
        super().__init__(client, record, persist)
        self.extra = None
        self.read_handle = self.write_handle = self.list_handle = None
        self.mutation_armed = False
        self.total = 0
        self.allowed.update((op, raw) for op, values in FIXED.items() for raw in values)
        self.allowed.add(((4956, 0), b'\0'))

    def prepare_request(self, packet):
        require(valid_frame(packet), 'Valid fixed collector transaction frame required')
        if packet[8] == 1:
            self.total += 1
            require(self.total <= 640, 'Collector transaction RPC ceiling exceeded')
            op, raw = struct.unpack_from('<HH', packet, 12), packet[18:-2]
            require(packet[10] == 0 and len(raw) == int.from_bytes(packet[16:18], 'little'),
                    'Exact collector request framing required')
            if op in FIXED:
                require(raw in FIXED[op], 'Outside fixed read-only collector arguments')
                return login.PreflightSession.prepare_request(self, packet)
            if op == profile.CONTROL or op[0] == 4826:
                require(self.extra == (op, raw), 'Only the one armed fixed file/control request may transmit')
                self.extra = None
                self.allowed.add((op, raw))
                return login.PreflightSession.prepare_request(self, packet)
        return super().prepare_request(packet)

    async def rpc(self, op, raw=b''):
        request = frame(self.channel, b'\0\xaf' + struct.pack('<HHH', *op, len(raw)) + raw)
        reply = await self.exchange(request, lambda p: len(p) >= 21 and p[10:16] == b'\1\xaf' + struct.pack('<HH', *op))
        require(len(reply) == 21 + int.from_bytes(reply[17:19], 'little'), 'Exact collector reply length required')
        return reply[16], reply[19:-2]

    async def once(self, op, raw):
        require(self.extra is None, 'Fixed request already pending')
        self.extra = op, raw
        try:
            answer = await self.rpc(op, raw)
            require(self.extra is None, 'Fixed request was not transmitted')
            return answer
        finally:
            self.extra = None

    async def apply(self):
        require(self.mutation_armed, 'One claimed fixed apply only')
        self.mutation_armed = False
        return await self.once(profile.CONTROL, profile.arguments(profile.APPLY))

    async def file(self, minor, raw):
        if minor == 11:
            require(self.list_handle is None and raw == b'\0' + profile.COMMAND_PATH.encode() + b'\0',
                    'Only fixed profile existence listing')
        elif minor in (12, 13):
            require(self.list_handle is not None and raw == self.list_handle, 'Only owned listing handle')
        elif minor == 2:
            require(self.read_handle is None and self.write_handle is None and raw in (
                b'\0\1\0\0\0' + profile.COMMAND_PATH.encode() + b'\0',
                b'\0\0\1\1\1' + profile.COMMAND_PATH.encode() + b'\0'), 'Only fixed profile open/create')
        elif minor == 3:
            require(raw in (self.read_handle, self.write_handle) and raw is not None, 'Only owned file close')
        elif minor == 4:
            require(self.read_handle is not None and len(raw) == 8 and raw[:4] == self.read_handle
                    and 1 <= int.from_bytes(raw[4:], 'little') <= 128, 'Only bounded owned read')
        elif minor == 5:
            require(self.write_handle is not None and 9 <= len(raw) <= 136 and raw[:4] == self.write_handle
                    and int.from_bytes(raw[4:8], 'little') == len(raw) - 8, 'Only bounded owned write')
        else:
            raise RuntimeError('No file removal, format or arbitrary file operation')
        code, data = await self.once((4826, minor), raw)
        if code == 0:
            if minor in (2, 11):
                require(len(data) == 4, 'Native handle width differs')
                if minor == 11:
                    self.list_handle = data
                elif raw[1] == 1:
                    self.read_handle = data
                else:
                    self.write_handle = data
            elif minor == 12:
                require(not data, 'Listing close reply differs')
                self.list_handle = None
            elif minor == 3:
                require(not data, 'File close reply differs')
                self.read_handle = self.write_handle = None
        return code, data


io = workers.prior.isolated('collector_acquisition.py', '_continuous_profile_file_io')
io.MARKER = profile.COMMAND_PATH
io.LOG_DIRECTORY, io.LOG_NAME = LOG_DIRECTORY, LOG


async def snapshot(session, expected, record, field, persist):
    values = []
    for chunks in inventory.policy.settings.RECORD_CHUNKS:
        parts = []
        for offset, width in chunks:
            code, raw = await session.rpc((4804, 2), struct.pack('<III', profile.GROUP, offset, width))
            require(code == 0 and len(raw) == 40 and not any(raw[width:]), 'Complete padded settings read required')
            parts.append(raw[:width])
        values.append(b''.join(parts))
    record[field] = [row.hex() for row in values]
    persist()
    require([fields(v) for v in values] == [fields(v) for v in expected], 'Collector record fields differ from approved preimage')
    return values


def plan_data():
    run, image = installation()
    names = set(login.SOURCES) | set(workers.SOURCES) | {'logging_collector_transaction.py',
        'test_logging_collector_transaction.py', 'logging_collector_finalization.py',
        'test_logging_collector_finalization.py', 'read_logging_inventory.py', 'collector_acquisition.py', 'record_json.py'}
    checks = workers.PRIVATE / 'transaction-v2-checks.txt'
    text = checks.read_text().replace('\r\n', '\n')
    require('Ran 6 tests' in text and '\nOK\n' in text and 'FAILED' not in text, 'Fixed provisioning checks required')
    prior = workers.PRIVATE / 'record-transaction'
    failed = json.loads((prior / 'result.json').read_bytes())
    require(failed['status'] == 'FIXED_COLLECTOR_PROVISIONING_STOPPED_NO_RETRY'
            and failed['error'] == "KeyError: 'blocks'" and not failed.get('signature_transmission_prepared')
            and not failed.get('marker_create_transmission_begun')
            and not (prior / 'authentication-attempt.json').exists()
            and not (prior / 'mutation-attempt.json').exists(), 'Preserved pre-authentication failure required')
    return dict(target_sha256=sha256(image).hexdigest(), profile_sha256=sha256(profile.build_config()).hexdigest(),
        sources={n: sha256((ROOT / n).read_bytes()).hexdigest() for n in names},
        proofs={p.relative_to(ROOT.parent).as_posix(): sha256(p.read_bytes()).hexdigest()
                for p in (run / 'result.json', review.h.REVIEW, finalization.ACCEPTANCE,
                          workers.INVENTORY, checks, execution.host.PLAN,
                          prior / 'result.json', prior / 'plan.json', prior / 'failed-source.py')},
        scope='One absent fixed profile creation/readback and exact channel8 cache CAS. No restart, recording start, settings outside the owned record, firmware, PIN, Wi-Fi or movement command.')


async def execute(record, image):
    persist = lambda: save(PRIVATE / 'result.json', record)
    read = login.read
    async with read.BleakClient(read.BLEDevice(read.address(), 'AM440 iQ', None), timeout=12, pair=False,
                                winrt={'use_cached_services': False, 'address_type': 'public'}) as client:
        session = Session(client, record, persist)
        await client.start_notify(read.READ, session.receive)
        try:
            await asyncio.sleep(5)
            await login.authenticate_fixed(session, PRIVATE, record, persist, image, login.service_key(login.KEY_SOURCE),
                claim=AUTH, plan_digest=sha256(PLAN.read_bytes()).hexdigest(), required_pin=False)
            prior = workers.records()
            actual = await snapshot(session, prior, record, 'records_before', persist)
            for op in ((5412, 11), (5412, 12), (5412, 19)):
                require(await session.rpc(op, struct.pack('<I', 8)) == (0, b'\0'), 'Unused non-internal idle channel8 required')
            code, storage = await session.rpc((4956, 0), b'\0')
            require(code == 0 and len(storage) == 28, 'Storage capacity read required')
            capacity, used, blocks, free, allocated, deleted, error = struct.unpack('<6Ii', storage)
            record['storage_before'] = dict(total=capacity, used=used, free_blocks=free, allocated_pages=allocated, deleted_pages=deleted)
            require(error == 0 and free >= 4 and capacity - used > 1024 * 1024,
                    'Measured storage margin required for the small profile; not an upload threshold')
            await io.create_marker(session, profile.build_config(), record, persist)
            record['before_apply'] = await read.status_snapshot(session)
            require(login.trace.admit_quiescent(record['before_apply'], 2) is False, 'Fresh stopped/paused PIN-off state required')
            login.trace.durable_claim(MUTATION, dict(plan_sha256=sha256(PLAN.read_bytes()).hexdigest(), scope='One fixed channel8 CAS; never replay an uncertain response'))
            session.mutation_armed = True
            record['mutation_transmission_begun'] = True
            persist()
            result = await session.apply()
            record['mutation_reply'] = dict(result=result[0], bytes=len(result[1]))
            require(result == (0, b''), 'Fixed native cache apply refused or malformed; no retry')
            record['mutation_acknowledged'] = True
            changed = list(prior)
            changed[8] = profile.channel_record()
            after = await snapshot(session, changed, record, 'records_after', persist)
            require(all(actual[i] == after[i] for i in range(12) if i != 8)
                    and all(actual[8][i] == after[8][i] for i in (1, 2, 3, 83)),
                    'Unrelated records or native padding changed')
            await asyncio.sleep(15)
            record['runtime_after_apply'] = []
            for op in ((5412, 12), (5412, 19)):
                code, raw = await session.rpc(op, struct.pack('<I', 8))
                record['runtime_after_apply'].append(dict(operation=list(op), result=code, reply_hex=raw.hex()))
            record['status'] = 'FIXED_LOG_PROFILE_AND_CACHE_APPLY_VERIFIED_NOT_RESTARTED'
        finally:
            if session.signature_sent:
                await session.service(4664, 15)
                require(await session.service(4664, 0) == b'\0', 'Public logout required')
                record['public_logout_verified'] = True
            require(session.read_handle is None and session.write_handle is None and session.list_handle is None,
                    'An owned file/listing handle remains open')
            await session.close_link()
            record['close_verified'] = 'close_link_response' in session.report
            if client.is_connected:
                await client.stop_notify(read.READ)
            persist()


def initial_record():
    # The qualified authentication helper appends all128 current fingerprints
    # to this list before it can claim or sign a Service challenge.
    return dict(status='FIXED_COLLECTOR_PROVISIONING_PENDING', blocks=[], firmware_actions=0,
                motion_requests=0, pin_requests=0, restart_commands=0)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--prepare', action='store_true')
    group.add_argument('--execute', action='store_true')
    args = parser.parse_args(argv)
    if args.prepare:
        data = plan_data()
        PRIVATE.mkdir(exist_ok=False)
        with PLAN.open('x') as out:
            json.dump(data, out, indent=2)
        print('FIXED_COLLECTOR_PROFILE_AND_RECORD_PREPARED')
        return 0
    if not args.execute:
        print('OFFLINE_COLLECTOR_PROVISIONING_NO_HARDWARE')
        return 0
    require(json.loads(PLAN.read_text()) == plan_data() and not AUTH.exists() and not MUTATION.exists(),
            'Fresh fixed provisioning plan required; never replay')
    _, image = installation()
    with login.read.NativeOperationGate(threading.Lock(), login.read.ReadOnlyJobs(login.read.APP_PRIVATE / 'observations.sqlite3'),
                                         login.read.APP_PRIVATE / 'native-activity.lock'):
        record = initial_record()
        try:
            asyncio.run(asyncio.wait_for(execute(record, image), 300))
            code = 0
        except Exception as error:
            record.update(status='FIXED_COLLECTOR_PROVISIONING_STOPPED_NO_RETRY', error=type(error).__name__ + ': ' + str(error))
            code = 1
        save(PRIVATE / 'result.json', record)
        print(json.dumps(dict(status=record['status'], error=record.get('error'))))
        return code


if __name__ == '__main__':
    raise SystemExit(main())
