"""One public Service challenge, direct parser, metadata-only reply tracing.

Never signs or logs in. No PIN, restart, firmware or logging control. A fresh
claim distinguishes this diagnostic from the closed, failed restart connection.
The response window is30s; ordinary replies and host writes have10s windows.
Progress records contain lengths, counters, timings and headers, never payloads.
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

import early_protocol_logging as early
from ble_status import WRITE
from ble_tls_trust_test import TrustSession
from capture_firmware_preflight import definitions as preflight_definitions
from stock_wifi_service_install import durable_claim
from stock_wifi_service_probe import save

read, require = early.read, early.require
PRIVATE = read.ROOT/'private/auth-challenge-trace-20261115'
PLAN, CLAIM = PRIVATE/'plan-v4.json', PRIVATE/'challenge-attempt.json'
WRITE_SECONDS, REPLY_SECONDS, CHALLENGE_SECONDS = 10, 10, 30
SOURCES = ('trace_auth_challenge.py', 'test_trace_auth_challenge.py', 'early_protocol_logging.py',
           'read_native_logging.py', 'ble_status.py', 'ble_tls_trust_test.py',
           'capture_firmware_preflight.py', 'capture_native_telemetry.py',
           'paused_wifi_service_connection.py', 'stock_wifi_service_connection.py',
           'firmware_preflight_schema.json', 'stock_wifi_service_install.py')


def audit():
    image = read.audit()
    methods = json.loads(read.archive.MODEL.read_text())['body']['methods']
    method = next(m for m in methods if m['family'] == 'Authentication' and m['command'] == 'InitiateAuthenticationV2')
    protocol = {p['key']: int(p['value']) for p in method['protocol']}
    require('IAUTHENTICAITON_LEVEL_NONE' in method['loginLevels']
            and (protocol['msgType'], protocol['subCmd']) == (4664, 10)
            and method['inParams'] == [{'name': 'loginLevel', 'type': 'tIAuthentication_LoginLevel'}]
            and method['outParams'] == [{'name': 'keyId', 'type': 'uint32'},
                                        {'name': 'challenge', 'type': 'byteArray', 'length': '32'}]
            and int(method['maxResponseTime']) == CHALLENGE_SECONDS*1000,
            'Exact public challenge shape and declared response deadline required')
    require(struct.unpack_from('<HHIHH', image, 0x203EC) == (4664, 10, 0x0817F0C9, 1, 0),
            'Native challenge dispatch differs')
    return image


def admit_quiescent(snapshot, login_level=0):
    """Typed quiescent read state with an explicit public or Service role.

    Observe STOP protection without changing it; this is no installation gate.
    A caller must separately qualify any authentication or restart action.
    """
    require(type(login_level) is int and login_level in (0, 2), "Public or Service observation only")
    rows, specs = snapshot['queries'], preflight_definitions()['methods']
    require(len(rows) == len(specs), 'Complete challenge preflight required')
    pin = None
    for row, spec in zip(rows, specs, strict=True):
        gate = spec['gate']
        value = (row.get('values') or {}).get(gate['field'], {}).get('value')
        kind = bool if spec['outputs'][0][1] == 'bool' else int
        require(row.get('name') == spec['name'] and row.get('operation') == spec['operation']
                and type(row.get('result')) is int and row['result'] == 0 and type(value) is kind,
                'Challenge preflight result, operation or type differs')
        if gate['id'] == 'pin':
            require(spec['name'] == 'TheftProtection.GetStopProtectionEnabled'
                    and spec['operation'] == [4736, 1] and kind is bool,
                    'Only the observed STOP-protection preference may vary')
            pin = value
        elif gate['id'] == 'state':
            require(value in (2, 5), 'Quiescent Paused/Stopped required')
        elif gate['id'] != 'operator':
            expected = login_level if gate['id'] == 'login' else gate.get('equals')
            require(value == expected if expected is not None else gate['minimum'] <= value <= gate['maximum'],
                    'Required challenge condition failed: '+gate['id'])
    require(type(pin) is bool, 'STOP-protection preference must be observed')
    return pin


def admit_challenge(snapshot):
    """Public nonce-only compatibility policy; never admits Service role."""
    return admit_quiescent(snapshot, 0)


def admit_auth_readiness(attempts, blocked, blocked_seconds):
    require(type(attempts) is list and len(attempts) == 4
            and all(type(value) is int and 0 <= value <= 5 for value in attempts),
            'Four bounded remaining-attempt counts required')
    require(type(blocked) is bool and blocked is False and type(blocked_seconds) is int and blocked_seconds == 0,
            'Authentication must report unblocked')
    require(attempts[1] > 0, 'At least one Service attempt must remain')


async def baseline(session, record, persist, image):
    await session.read_status('Main', 40, queries=(('node_version', 96, 0), ('serial', 4698, 10)))
    early.identity(session)
    await read.keep_awake(session)
    record['before'] = await read.status_snapshot(session)
    record['stop_protection_before'] = admit_challenge(record['before'])
    persist()
    for index, offset in enumerate(range(0, 0x200000, 0x4000)):
        if index % 16 == 0:
            await read.keep_awake(session)
        digest = await read.verifier.read_fingerprint(session, offset)
        require(digest == sha256(image[offset:offset+0x4000]).digest(), 'Current image differs from baseline')
        record['blocks'].append(dict(offset=offset, sha256=digest.hex()))
        if (index+1) % 16 == 0:
            persist()
    read.verifier.check_blocks(record['blocks'], image)
    persist()


def metadata(packet):
    result = dict(bytes=len(packet), channel=int.from_bytes(packet[4:8], 'little'),
                  linked=packet[8], message_type=packet[10])
    if packet[8] == 1 and packet[10] in (0, 1) and len(packet) >= 20:
        result.update(transaction=packet[11], operation=list(struct.unpack_from('<HH', packet, 12)))
        if packet[10] == 1:
            result['result'] = packet[16]
    return result


class TraceQueue(asyncio.Queue):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner

    def put_nowait(self, packet):
        self.owner.note('receive', packet)
        super().put_nowait(packet)


class ChallengeSession(read.LoggingSession):
    service = TrustSession.service

    def __init__(self, client, record, persist=lambda: None):
        super().__init__(client)
        self.allowed.update((((4664, 10), b'\2'), ((4664, 15), b''), ((4664, 22), b''),
                             ((4664, 1), b''), ((4664, 2), b'')))
        self.record, self.persist = record, persist
        self.challenge_sent, self.logout_sent = False, False
        self.input_counts = record.setdefault('input_counts', dict(notification_chunks=0, notification_bytes=0,
                                                                  valid_frames=0, decoder_buffer_bytes=0))
        self.queue = TraceQueue(self)
        # Never retain received challenges or transmitted authentication bodies.
        self.report['received_chunks'] = early.SilentList()
        self.report['sent_packets'] = early.SilentList()

    def receive(self, sender, data):
        self.input_counts['notification_chunks'] += 1
        self.input_counts['notification_bytes'] += len(data)
        try:
            super().receive(sender, data)
        finally:
            self.input_counts['decoder_buffer_bytes'] = len(self.buffer)

    def note(self, direction, packet):
        if direction == 'receive':
            self.input_counts['valid_frames'] += 1
        rows = self.record.setdefault('packet_metadata', [])
        if len(rows) < 512:
            rows.append(dict(direction=direction, observed_at=datetime.now(timezone.utc).isoformat(), **metadata(packet)))
        else:
            self.record['metadata_overflow'] = True

    def prepare_request(self, packet):
        if packet[8] == 1 and len(packet) >= 20 and packet[10] == 0:
            op = struct.unpack_from('<HH', packet, 12)
            if op == (4664, 10):
                require(not self.challenge_sent and packet[18:-2] == b'\2', 'One Service challenge only')
                self.challenge_sent = True
            if op == (4664, 15):
                require(self.challenge_sent and not self.logout_sent, 'One owned challenge cleanup only')
                self.logout_sent = True
        return super().prepare_request(packet)

    async def auth_block_getter(self, minor):
        require(minor in (1, 2), 'Only public authentication block/time getters allowed')
        from ble_status import frame
        request = frame(self.channel, b'\0\xaf'+struct.pack('<HHH', 4664, minor, 0))
        response = await self.exchange(request, lambda p: len(p) >= 21
                                       and p[10:16] == b'\1\xaf'+struct.pack('<HH', 4664, minor))
        body = response[19:-2]
        require(response[16] == 0 and len(response) == int.from_bytes(response[17:19], 'little')+21
                and len(body) == (1 if minor == 1 else 4), 'Public block/time reply differs')
        if minor == 1:
            require(body in (b'\0', b'\1'), 'Boolean block result required')
            return bool(body[0])
        return int.from_bytes(body, 'little')

    def reply_window(self, request):
        is_challenge = request[8] == 1 and request[12:16] == struct.pack('<HH', 4664, 10)
        return CHALLENGE_SECONDS if is_challenge else REPLY_SECONDS

    async def exchange(self, request, predicate):
        request = self.prepare_request(request)
        self.note('send', request)
        is_challenge = request[8] == 1 and request[12:16] == struct.pack('<HH', 4664, 10)
        rows = self.record.setdefault('exchanges', [])
        require(len(rows) < getattr(self, 'exchange_limit', 200), 'Exchange progress bound exceeded')
        row = dict(request=metadata(request), started_at=datetime.now(timezone.utc).isoformat(),
                   stage='host_write', host_write_calls_expected=(len(request)+16)//17,
                   host_write_calls_completed=0, request_write_complete=False, unmatched_frames=0)
        rows.append(row)
        if is_challenge:
            self.record['challenge_exchange_index'] = len(rows)-1
        incoming = dict(self.input_counts)
        started = time.monotonic()
        try:
            if is_challenge:
                self.persist()
            async with asyncio.timeout(WRITE_SECONDS):
                for offset in range(0, len(request), 17):
                    await self.client.write_gatt_char(WRITE, request[offset:offset+17], response=False)
                    row['host_write_calls_completed'] += 1
                    if is_challenge:
                        self.persist()
            row.update(request_write_complete=True, host_write_seconds=round(time.monotonic()-started, 6),
                       stage='reply_wait', reply_wait_started_at=datetime.now(timezone.utc).isoformat(),
                       reply_deadline_seconds=self.reply_window(request))
            if is_challenge:
                self.persist()
            waiting = time.monotonic()
            async with asyncio.timeout(row['reply_deadline_seconds']):
                while True:
                    response = await self.queue.get()
                    if self.response_matches(request, response, predicate):
                        row.update(stage='reply_matched', reply_header=metadata(response),
                                   reply_wait_seconds=round(time.monotonic()-waiting, 6))
                        if is_challenge:
                            self.record['challenge_reply_elapsed_seconds'] = round(time.monotonic()-started, 6)
                        return response
                    row['unmatched_frames'] += 1
                    headers = row.setdefault('unmatched_headers', [])
                    if len(headers) < 8:
                        headers.append(metadata(response))
        except BaseException as error:
            row.update(failure_stage=row['stage'], error_type=type(error).__name__)
            raise
        finally:
            row.update(finished_at=datetime.now(timezone.utc).isoformat(),
                       total_seconds=round(time.monotonic()-started, 6),
                       notification_chunks=self.input_counts['notification_chunks']-incoming['notification_chunks'],
                       notification_bytes=self.input_counts['notification_bytes']-incoming['notification_bytes'],
                       valid_frames=self.input_counts['valid_frames']-incoming['valid_frames'],
                       decoder_buffer_bytes=len(self.buffer))
            if is_challenge:
                self.persist()


def preparation():
    image = audit()
    plan = json.loads(PLAN.read_text())
    require(set(plan['sources']) == set(SOURCES), 'Complete direct-trace seal required')
    for name, digest in plan['sources'].items():
        require(sha256((read.ROOT/name).read_bytes()).hexdigest() == digest, 'Changed trace source: '+name)
    for name, digest in plan['proofs'].items():
        require(sha256((read.ROOT.parent/name).read_bytes()).hexdigest() == digest, 'Changed trace proof: '+name)
    require(not CLAIM.exists(), 'Challenge diagnostic already claimed; no replay')
    return image


async def capture(run, record, image):
    persist = lambda: save(run/'result.json', record)
    async with read.BleakClient(read.BLEDevice(read.address(), 'AM440 iQ', None), timeout=12, pair=False,
                               winrt={'use_cached_services': False, 'address_type': 'public'}) as client:
        session = ChallengeSession(client, record, persist)
        await client.start_notify(read.READ, session.receive)
        try:
            await asyncio.sleep(5)
            await baseline(session, record, persist, image)
            require(await session.service(4664, 0) == b'\0', 'Public role required')
            attempts = await session.service(4664, 22)
            require(len(attempts) == 16, 'Four remaining-attempt fields required')
            record['remaining_attempts_before'] = list(struct.unpack('<4I', attempts))
            record['authentication_blocked_before'] = await session.auth_block_getter(1)
            record['blocked_seconds_before'] = await session.auth_block_getter(2)
            persist()
            admit_auth_readiness(record['remaining_attempts_before'], record['authentication_blocked_before'],
                                 record['blocked_seconds_before'])
            await read.keep_awake(session)
            durable_claim(CLAIM, dict(run=str(run), plan_sha256=sha256(PLAN.read_bytes()).hexdigest(),
                                     scope='New direct-parser Service challenge only. Never sign, login, restart or replay.'))
            record['challenge_claimed'] = True
            persist()
            challenge = await session.service(4664, 10, b'\2')
            require(len(challenge) == 36 and int.from_bytes(challenge[:4], 'little') == 2, 'Expected challenge/key2 format required')
            record.update(challenge_reply_known=True, challenge_bytes=36, challenge_key_id=2)
            # Do not retain, hash, print or sign the challenge.
            del challenge
            persist()
        finally:
            if session.challenge_sent:
                record['challenge_transmission_prepared'] = True
                try:
                    await session.service(4664, 15)
                    require(await session.service(4664, 0) == b'\0', 'Public cleanup role required')
                    record['public_logout_verified'] = True
                    attempts = await session.service(4664, 22)
                    require(len(attempts) == 16, 'Final attempts layout differs')
                    record['remaining_attempts_after'] = list(struct.unpack('<4I', attempts))
                    record['authentication_blocked_after'] = await session.auth_block_getter(1)
                    record['blocked_seconds_after'] = await session.auth_block_getter(2)
                    admit_auth_readiness(record['remaining_attempts_after'], record['authentication_blocked_after'],
                                         record['blocked_seconds_after'])
                    require(record['remaining_attempts_after'] == record['remaining_attempts_before'],
                            'Authentication attempt counters changed')
                    record['authentication_attempts_unchanged'] = True
                    record['after'] = await read.status_snapshot(session)
                    record['stop_protection_after'] = admit_challenge(record['after'])
                    require(record['stop_protection_after'] == record['stop_protection_before'],
                            'Observed STOP-protection preference changed')
                    record['stop_protection_unchanged'] = True
                    record['identity_after'] = await read.identity_again(session, read.SERIAL)
                except Exception as error:
                    record['cleanup_error_type'] = type(error).__name__
            await session.close_link()
            record['logical_link_close_verified'] = 'close_link_response' in session.report
            await client.stop_notify(read.READ)
            record['rpc_count'] = session.rpc_count
            persist()
    require(record.get('challenge_reply_known') and record.get('public_logout_verified')
            and record.get('logical_link_close_verified') and record.get('stop_protection_unchanged')
            and record.get('authentication_attempts_unchanged') and not record.get('metadata_overflow'),
            'Challenge trace or cleanup incomplete')
    record['status'] = 'DIRECT_PUBLIC_CHALLENGE_REPLY_AND_CLEANUP_VERIFIED_NO_LOGIN'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute', action='store_true')
    args = parser.parse_args(argv)
    if not args.execute:
        audit()
        print('OFFLINE_CHALLENGE_TRACE_NO_HARDWARE')
        return 0
    image = preparation()
    with read.NativeOperationGate(threading.Lock(), read.ReadOnlyJobs(read.APP_PRIVATE/'observations.sqlite3'), read.APP_PRIVATE/'native-activity.lock'):
        run = PRIVATE/('trace-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
        run.mkdir()
        record = dict(status='DIRECT_CHALLENGE_TRACE_PENDING', blocks=[], firmware_actions=0, restart_commands=0,
                      signature_requests=0, pin_requests=0, motion_requests=0, baseline_sha256=read.archive.BASE_SHA,
                      plan_sha256=sha256(PLAN.read_bytes()).hexdigest())
        try:
            asyncio.run(asyncio.wait_for(capture(run, record, image), timeout=110))
            code = 0
        except Exception as error:
            record.update(status='DIRECT_CHALLENGE_TRACE_STOPPED_NO_RETRY', error=type(error).__name__+': '+str(error))
            code = 1
        save(run/'result.json', record)
        print(json.dumps(dict(status=record['status'], run=str(run), error=record.get('error'))))
        return code


if __name__ == '__main__':
    raise SystemExit(main())
