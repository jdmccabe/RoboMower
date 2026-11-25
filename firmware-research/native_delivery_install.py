"""One normal-owner logging installation or exact restore; offline by default.

The four fixed signed files are uploaded/read back once over Bluetooth.
Only an ordinary owner PIN, signed extraction and one PowerCycle are used.
No vendor credential, encryption, motion, security setting or endpoint change.
"""
import argparse
import asyncio
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import struct
import sys
import threading
import time

from bleak import BleakClient
from bleak.backends.device import BLEDevice
from ble_status import READ, WRITE, frame, valid_frame
from decode_collector_capture import model, method_index
import native_delivery_bundle as package
import owner_power_cycle as owner
from owner_package_transfer import FixedPackageFiles, FS, transfer
from record_json import save

ROOT, PRIVATE = package.ROOT, package.PRIVATE
STAGE, RETIRE = (4842, 1), (4842, 2)


def now():
    return datetime.now(timezone.utc).isoformat()


def claim(run, name, document):
    with (run / name).open('x', encoding='utf-8') as stream:
        json.dump(document, stream, indent=2)
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())


def audit():
    owner.audit()
    methods = method_index(model())
    for op in FS | {STAGE, RETIRE}:
        row, = methods[op]
        owner.require('IAUTHENTICAITON_LEVEL_NONE' in row['loginLevels']
                      and 'IAUTHENTICATION_LEVEL_OPERATOR' in row['loginLevels'],
                      'Normal owner file/staging permission must be declared.')
    row, = methods[STAGE]
    owner.require(row['inParams'] == [{'name':'fileName','type':'ascii','length':'196'}] and not row['outParams'],
                  'Exact signed extraction signature required.')
    row, = methods[RETIRE]
    owner.require(not row['inParams'] and not row['outParams'], 'Exact native retirement signature required.')


def admit(state, role, *, files_only=False):
    checked = dict(state)
    if files_only:
        owner.require(state.get('connection') in (0, 1, 2), 'Unknown transport state during file copy.')
        # A file copy neither controls nor installs through the FOTA transport.
        # Programming/restart still require an actually disconnected snapshot.
        checked['connection'] = 0
    owner.admit(checked, role)
    owner.require(state['pin_required'] == 0, 'The qualified update requires Require PIN code off.')


class InstallSession(owner.CycleSession):
    def __init__(self, client, item, *, verify_only=False):
        super().__init__(client)
        self.item = item
        self.files = FixedPackageFiles(item['files'], verify_only=verify_only)
        self.stage_argument = item['name'].encode('ascii').ljust(196, b'\0')
        self.stage_until = self.retire_until = 0
        self.stage_sent = self.stage_acknowledged = self.retire_sent = False
        self.owned_stage_verified = False
        self.file_calls = 0
        self.retirement_authorized = False

    def prepare_request(self, request):
        if valid_frame(request) and request[8] == 1 and len(request) >= 20:
            op, data = tuple(struct.unpack_from('<HH', request, 12)), request[18:-2]
            if op in FS or op == STAGE or op == RETIRE:
                owner.require(request[10] == 0 and int.from_bytes(request[4:8], 'little') == self.channel
                              and len(data) == int.from_bytes(request[16:18], 'little'),
                              'Exact current owned RPC frame required.')
                owner.require(self.identity_verified and self.image_verified, 'Verify the complete owner image first.')
                if op in FS:
                    owner.require(self.operator_verified and self.login_attempted and
                                  self.files.pending is not None and self.files.pending[:2] == (op, data),
                                  'Only the serialized fixed owner files may be transferred.')
                elif op == STAGE:
                    owner.require(self.operator_verified and self.login_attempted and
                                  self.files.verified == set(self.files.files) and not self.files.failed
                                  and not self.files.handles and not self.files.listings
                                  and not self.stage_sent and time.monotonic() <= self.stage_until
                                  and data == self.stage_argument, 'Only one freshly armed exact signed stage.')
                    self.stage_sent = True  # Includes an uncertain acknowledgement.
                else:
                    owner.require(self.owned_stage_verified and self.retirement_authorized and not self.retire_sent
                                  and time.monotonic() <= self.retire_until and data == b'',
                                  'Only one fresh retirement of this observed owned stage.')
                    self.retire_sent = True
                self.allowed.add((op, data))
                try:
                    return super().prepare_request(request)
                finally:
                    self.allowed.discard((op, data))
        return super().prepare_request(request)

    async def exchange(self, request, predicate):
        owner.require(not (len(request) >= 20 and request[8] == 1 and
                           tuple(struct.unpack_from('<HH', request, 12)) == (4664, 4)),
                      'Owner PIN must use the existing redacted exchange.')
        request = self.prepare_request(request)
        linked = request[8] == 1 and len(request) >= 20
        op = tuple(struct.unpack_from('<HH', request, 12)) if linked else None
        self.report['sent_packets'].append(dict(operation=list(op) if op else None,
                                               transaction_id=request[11] if linked else None,
                                               frame_bytes=len(request), payload='NOT_RETAINED'))
        for offset in range(0, len(request), 17):
            await self.client.write_gatt_char(WRITE, request[offset:offset+17], response=False)
        async with asyncio.timeout(90 if op == STAGE else 10):
            while True:
                response = await self.queue.get()
                if self.response_matches(request, response, predicate):
                    return response

    async def raw_file_rpc(self, op, data):
        if self.file_calls % 16 == 0:
            await self.rpc((4674, 2))
        if self.file_calls % 64 == 0:
            admit(await owner.snapshot(self), 1, files_only=True)
        request = frame(self.channel, b'\0\xaf' + struct.pack('<HHH', *op, len(data)) + data)
        response = await self.exchange(request, lambda p: len(p) >= 21 and
                                       p[10:16] == b'\1\xaf' + struct.pack('<HH', *op))
        owner.require(len(response) == 21 + int.from_bytes(response[17:19], 'little'), 'File response width differs.')
        self.file_calls += 1
        return response[16], response[19:-2]

    def arm_stage(self, state):
        admit(state, 1)
        owner.require(self.identity_verified and self.image_verified and self.operator_verified
                      and self.files.verified == set(self.files.files) and not self.files.failed
                      and not self.stage_sent, 'Exact verified owner files and fresh state required.')
        self.stage_until = time.monotonic() + 5

    def arm_cycle(self, state):
        owner.require(self.stage_sent and self.stage_acknowledged, 'Only a confirmed owned stage can be activated.')
        admit(state, 1)
        super().arm_cycle(state)

    def arm_retirement(self, state):
        admit(state, 0)
        owner.require(self.identity_verified and self.image_verified and self.owned_stage_verified and not self.retire_sent,
                      'Owned post-install image proof required before retiring staging.')
        self.retirement_authorized = True
        self.retire_until = time.monotonic() + 5


async def disconnected(session, record, label, persist):
    observations = []
    record[label] = observations
    for index in range(8):
        state = await owner.snapshot(session)
        observations.append(state)
        persist()
        if state['connection'] != 1:
            admit(state, 1 if session.operator_verified else 0)
            return state
        admit(state, 1 if session.operator_verified else 0, files_only=True)
        if index < 7:
            await asyncio.sleep(1)
    raise RuntimeError('Native connection did not settle; no stage or restart sent.')


async def program(session, item, run, record, pin, persist):
    await owner.identity(session)
    await session.rpc((4674, 2))
    record['before'] = await disconnected(session, record, 'initial_state', persist)
    session.image_verified = False
    record['before_blocks'] = []
    await owner.fingerprints(session, item['before'], record['before_blocks'], persist)
    record['fresh_before_login'] = await disconnected(session, record, 'pre_login_state', persist)
    if pin is None:
        record['status'] = 'OWNER_LOGGING_PUBLIC_PREFLIGHT_VERIFIED_NOT_SENT'
        return
    counts = await session.rpc((4664, 22))
    owner.require(len(counts) == 16, 'Four owner-attempt counters required.')
    record['owner_attempts_before'] = list(struct.unpack('<4I', counts))
    session.counter_observed_at = time.monotonic()
    session.arm(pin, record['owner_attempts_before'][3], 0)
    pin = None
    claim(run, 'owner-login-claim.json', dict(operation=[4664,4], replay_allowed=False, at=now()))
    owner.require(await session.enter_pin() == 0 and await session.rpc((4664, 0)) == b'\1',
                  'Normal owner authentication was refused; no retry.')
    session.operator_verified = True
    record['before_transfer'] = await owner.snapshot(session)
    admit(record['before_transfer'], 1, files_only=True)
    record['phase'] = 'fixed_package_transfer'
    persist()
    def transfer_progress():
        record['transfer'] = session.files.report()
        persist()
    claim(run, 'file-transfer-claim.json', dict(names=list(item['files']), verify_only=session.files.verify_only,
                                               before_sha256=item['before_sha256'], at=now(), replay_allowed=False))
    try:
        record['transfer'] = await transfer(session.files, session.raw_file_rpc, transfer_progress)
    finally:
        transfer_progress()
    record['phase'] = 'fresh_image_before_stage'
    session.image_verified = False
    record['pre_stage_blocks'] = []
    await owner.fingerprints(session, item['before'], record['pre_stage_blocks'], persist)
    state = await disconnected(session, record, 'pre_stage_state', persist)
    session.arm_stage(state)
    claim(run, 'signed-stage-claim.json', dict(name=item['name'], payload_sha256=sha256(item['payload']).hexdigest(),
                                              replay_allowed=False, at=now()))
    record.update(phase='signed_stage', stage_may_have_been_sent=True)
    persist()
    owner.require(await session.rpc(STAGE, session.stage_argument) == b'', 'Signed stage not confirmed; no retry.')
    session.stage_acknowledged = True
    record['stage_acknowledged'] = True
    state = await disconnected(session, record, 'pre_cycle_state', persist)
    session.arm_cycle(state)
    claim(run, 'cycle-claim.json', dict(operation=list(owner.CYCLE), argument_hex='03', replay_allowed=False, at=now()))
    record.update(phase='ordinary_owner_activation', cycle_may_have_been_sent=True)
    persist()
    owner.require(await session.rpc(owner.CYCLE, b'\3') == b'', 'Activation reply uncertain; no retry.')
    record.update(status='OWNER_LOGGING_ACTIVATION_ACKNOWLEDGED_OBSERVATION_PENDING', cycle_acknowledged=True)
    persist()


async def capture(run, record, item, pin):
    persist = lambda: save(run / 'result.json', record)
    record['hardware_contacted'] = True
    persist()
    device = BLEDevice(owner.ADDRESS, 'AM440 iQ', None)
    async with BleakClient(device, timeout=12, pair=False,
                           winrt={'use_cached_services':False, 'address_type':'public'}) as client:
        session = InstallSession(client, item, verify_only=record['mode'] == 'restore')
        record['transport'] = session.report
        await client.start_notify(READ, session.receive)
        try:
            await asyncio.sleep(5)
            await program(session, item, run, record, pin, persist)
        finally:
            pin = None
            record.update(pin_submitted_once=session.login_attempted, stage_request_prepared=session.stage_sent,
                          cycle_request_prepared=session.cycle_sent, transfer=session.files.report())
            if client.is_connected and not record['cycle_may_have_been_sent']:
                if session.login_attempted:
                    try:
                        owner.require(await session.rpc((4664,15)) == b'' and await session.rpc((4664,0)) == b'\0',
                                      'Owner logout not confirmed.')
                        record['logout_verified'] = True
                    except Exception as error:
                        record['logout_error_type'] = type(error).__name__
                try:
                    await session.close_link()
                    record['link_close_verified'] = 'close_link_response' in session.report
                except Exception as error:
                    record['close_error_type'] = type(error).__name__
            if client.is_connected:
                try:
                    await client.stop_notify(READ)
                except Exception:
                    pass
            persist()


async def observe(run, record, item):
    persist = lambda: save(run / 'result.json', record)
    # Exactly one new read-only connection after the owned restart; no control
    # replay. Failure preserves the current mower state for a separate review.
    await asyncio.sleep(12)
    device = BLEDevice(owner.ADDRESS, 'AM440 iQ', None)
    async with BleakClient(device, timeout=12, pair=False,
                           winrt={'use_cached_services':False, 'address_type':'public'}) as client:
        session = InstallSession(client, item)
        record['post_transport'] = session.report
        await client.start_notify(READ, session.receive)
        try:
            await asyncio.sleep(5)
            await owner.identity(session)
            await session.rpc((4674,2))
            record['after_blocks'] = []
            await owner.fingerprints(session, item['after'], record['after_blocks'], persist)
            record['stable_versions'] = []
            for index in range(12):
                owner.require((await session.rpc((96,0))).rstrip(b'\0') == owner.VERSION.encode(), 'Post-install Main version changed.')
                record['stable_versions'].append(now())
                if index % 3 == 0:
                    await session.rpc((4674,2))
                persist()
                await asyncio.sleep(5)
            state = await disconnected(session, record, 'after_state', persist)
            record['after'] = state
            record['exact_image_and_stable_minute_verified'] = True
            session.owned_stage_verified = record['stage_request_prepared'] and record['cycle_request_prepared']
            session.arm_retirement(state)
            claim(run, 'retirement-claim.json', dict(operation=list(RETIRE), observed_after_sha256=item['after_sha256'],
                                                   replay_allowed=False, at=now()))
            record['retirement_may_have_been_sent'] = True
            persist()
            owner.require(await session.rpc(RETIRE) == b'', 'Owned installer retirement unconfirmed; no retry.')
            record['retirement_acknowledged'] = True
            record['status'] = 'OWNER_LOGGING_IMAGE_VERIFIED_SCREEN_AND_FIELD_CHECKS_PENDING'
            record['limits'] = ('Public image/stability and retirement acknowledgement only. No independent SPI-header readback, '
                                'no proof of absence of short extra restarts, no owner screen or field acceptance.')
        finally:
            await session.close_link()
            record['post_link_close_verified'] = 'close_link_response' in session.report
            if client.is_connected:
                await client.stop_notify(READ)
            persist()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--preflight', action='store_true')
    action.add_argument('--execute', action='store_true')
    parser.add_argument('--mode', choices=('diagnostic','restore'), default='diagnostic')
    parser.add_argument('--run', type=Path)
    args = parser.parse_args()
    audit()
    if not args.preflight and not args.execute:
        package.assets(args.mode)
        print('OFFLINE_OWNER_LOGGING_INSTALLER_CONTRACT_NO_HARDWARE')
        return 0
    item = package.bundle(args.mode)
    owner.require(args.run is not None, 'Fresh private run directory required.')
    run = args.run.resolve()
    owner.require(run.is_relative_to((PRIVATE/'execution').resolve()) and not run.exists(), 'Preserve all prior attempts.')
    pin = owner.parse_pin(sys.stdin.readline(32).rstrip('\r\n')) if args.execute else None
    run.mkdir(parents=True)
    record = dict(status='OWNER_LOGGING_INSTALL_PENDING', phase='native_lease', mode=args.mode,
                  started_at=now(), hardware_contacted=False, before_sha256=item['before_sha256'],
                  after_sha256=item['after_sha256'], release_sha256=item['release_sha256'],
                  source_sha256=sha256(Path(__file__).read_bytes()).hexdigest(), vendor_credentials_used=False,
                  encryption_added=False, motion_requests=0, settings_requests=0, stage_may_have_been_sent=False,
                  cycle_may_have_been_sent=False, retirement_may_have_been_sent=False)
    save(run/'result.json', record)
    try:
        with owner.NativeOperationGate(threading.Lock(), owner.ReadOnlyJobs(owner.APP_PRIVATE/'observations.sqlite3'),
                                       owner.APP_PRIVATE/'native-activity.lock'):
            asyncio.run(asyncio.wait_for(capture(run, record, item, pin), 1500))
            pin = None
            if record['cycle_may_have_been_sent']:
                asyncio.run(asyncio.wait_for(observe(run, record, item), 240))
    except Exception as error:
        record.update(status='OWNER_LOGGING_STOPPED_REVIEW_REQUIRED_NO_REPLAY', error_type=type(error).__name__)
    finally:
        pin = None
        record['finished_at'] = now()
        save(run/'result.json', record)
    print(json.dumps(dict(status=record['status'], result=str(run/'result.json'))))
    return 0 if record['status'] in ('OWNER_LOGGING_PUBLIC_PREFLIGHT_VERIFIED_NOT_SENT',
                                     'OWNER_LOGGING_IMAGE_VERIFIED_SCREEN_AND_FIELD_CHECKS_PENDING') else 1


if __name__ == '__main__':
    raise SystemExit(main())
