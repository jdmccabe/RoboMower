"""One fixed Service login/logout, no firmware, PIN setting, restart or motion.

Fresh image, typed state, native battery readiness, block status and the local
key's matching public modulus are required. Auth packets use declared30s reply
windows. Trace headers only; no nonce, signature, key or PIN is saved.
"""
import argparse
import asyncio
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import struct
import threading

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding
from ble_service_read import service_key
from ble_status import Session as FramingSession, frame, valid_frame
from ble_tls_trust_test import TrustSession
from capture_firmware_preflight import PreflightSession
import trace_auth_challenge as trace

read, require = trace.read, trace.require
PRIVATE = read.ROOT/'private/service-login-diagnostic-20261118'
PLAN, CLAIM = PRIVATE/'plan.json', PRIVATE/'authentication-attempt.json'
KEY_SOURCE = read.ROOT/'private/tif-decompiled/TifBase.Robotics.MowerInterface.G4/Security.cs'
SOURCES = ('service_login_diagnostic.py', 'test_service_login_diagnostic.py', 'trace_auth_challenge.py',
           'read_native_logging.py', 'early_protocol_logging.py', 'ble_status.py', 'ble_service_read.py',
           'ble_tls_trust_test.py', 'capture_firmware_preflight.py', 'capture_native_telemetry.py',
           'paused_wifi_service_connection.py', 'stock_wifi_service_connection.py',
           'stock_wifi_service_install.py', 'stock_wifi_service_probe.py',
           'wireless_verifier_host.py', 'ram_flash_host.py', 'firmware_preflight_schema.json')


class LoginSession(PreflightSession):
    service = TrustSession.service
    note = trace.ChallengeSession.note
    exchange = trace.ChallengeSession.exchange
    auth_block_getter = trace.ChallengeSession.auth_block_getter
    exchange_limit = 240

    def __init__(self, client, record, persist=lambda: None):
        super().__init__(client)
        self.record, self.persist = record, persist
        self.input_counts = record.setdefault('input_counts', dict(notification_chunks=0, notification_bytes=0,
                                                                  valid_frames=0, decoder_buffer_bytes=0))
        self.queue = trace.TraceQueue(self)
        self.report['received_chunks'] = trace.early.SilentList()
        self.report['sent_packets'] = trace.early.SilentList()
        self.allowed.update(((4664, minor), b'') for minor in (1, 2, 15, 22))
        self.allowed.add(((4664, 10), b'\2'))
        self.allowed.add(((4106, 25), b''))
        self.rpc_count, self.challenge_sent, self.signature_sent, self.logout_sent = 0, False, False, False
        self.expected_signature = None

    def receive(self, sender, data):
        self.input_counts['notification_chunks'] += 1
        self.input_counts['notification_bytes'] += len(data)
        try:
            FramingSession.receive(self, sender, data)
        finally:
            self.input_counts['decoder_buffer_bytes'] = len(self.buffer)

    def reply_window(self, request):
        operation = struct.unpack_from('<HH', request, 12) if request[8] == 1 and len(request) >= 20 else None
        return 30 if operation in ((4664, 10), (4664, 11)) else 10

    def prepare_request(self, packet):
        require(valid_frame(packet), 'Valid outgoing frame required')
        if packet[8] == 1 and len(packet) >= 20 and packet[10] == 0:
            op, data = struct.unpack_from('<HH', packet, 12), packet[18:-2]
            if op == (4664, 10):
                require(not self.challenge_sent and data == b'\2', 'One fresh Service challenge only')
                self.challenge_sent = True
            elif op == (4664, 11):
                require(self.challenge_sent and not self.signature_sent and len(data) == 256
                        and self.expected_signature is not None and data == self.expected_signature,
                        'One reviewed Service signature only')
                self.signature_sent = True
                self.allowed.add((op, data))
                self.record['signature_transmission_prepared'] = True
                self.persist()
            elif op == (4664, 15):
                require(self.signature_sent and not self.logout_sent, 'One own signed-session logout only')
                self.logout_sent = True
            self.rpc_count += 1
            require(self.rpc_count <= 224, 'Fixed login diagnostic RPC bound exceeded')
        return super().prepare_request(packet)

    async def battery_ready(self):
        request = frame(self.channel, b'\0\xaf'+struct.pack('<HHH', 4106, 25, 0))
        reply = await self.exchange(request, lambda p: len(p) >= 21
                                    and p[10:16] == b'\1\xaf'+struct.pack('<HH', 4106, 25))
        require(len(reply) == 22 and reply[16] == 0 and reply[17:19] == b'\1\0'
                and reply[19] in (0, 1), 'Public battery-ready response differs')
        return bool(reply[19])


def matching_key(image, key):
    public = key.public_key().public_numbers()
    require(public.e == 65537 and public.n.to_bytes(256, 'big') == image[0x1746B0:0x1747B0],
            'Local Service key does not match the exact firmware public modulus')


def audit_authentication():
    image = trace.audit()
    model = json.loads(read.archive.MODEL.read_text())['body']['methods']
    method = next(m for m in model if m['family'] == 'Authentication' and m['command'] == 'ChallengeResponseV2')
    require(int(method['maxResponseTime']) == 30000
            and method['inParams'] == [{'name': 'challengeResponse', 'type': 'byteArray', 'length': '256'}]
            and struct.unpack_from('<HHIHH', image, 0x203F8) == (4664, 11, 0x0817F109, 256, 0),
            'Exact signature shape/deadline/native dispatch required')
    return image


def preparation():
    image = audit_authentication()
    plan = json.loads(PLAN.read_text())
    require(set(plan['sources']) == set(SOURCES), 'Complete fixed login source seal required')
    for name, digest in plan['sources'].items():
        require(sha256((read.ROOT/name).read_bytes()).hexdigest() == digest, 'Login source changed: '+name)
    for name, digest in plan['proofs'].items():
        require(sha256((read.ROOT.parent/name).read_bytes()).hexdigest() == digest, 'Login proof changed: '+name)
    require(not CLAIM.exists(), 'Login transaction already claimed; never replay')
    return image


async def authenticate_fixed(session, run, record, persist, image, key, *, claim, plan_digest, required_pin=None):
    """Fixed qualified login flow; each caller supplies a new durable claim."""
    matching_key(image, key)
    await session.read_status('Main', 40, queries=(('node_version', 96, 0), ('serial', 4698, 10)))
    trace.early.identity(session)
    await read.keep_awake(session)
    # Bounded public settling only. No mutation is retried, and a0%
    # default is never replaced by a remembered good battery value.
    record['battery_ready_samples'] = []
    for _ in range(8):
        ready = await session.battery_ready()
        record['battery_ready_samples'].append(ready)
        persist()
        if ready:
            break
        await asyncio.sleep(2)
    require(ready, 'Native battery data did not become ready')
    record['before'] = await read.status_snapshot(session)
    record['pin_before'] = trace.admit_challenge(record['before'])
    require(required_pin is None or type(required_pin) is bool, 'Optional PIN policy must be Boolean')
    if required_pin is not None:
        require(record['pin_before'] is required_pin, 'Required native PIN preference differs; no authentication')
    for index, offset in enumerate(range(0, 0x200000, 0x4000)):
        if index % 16 == 0:
            await read.keep_awake(session)
        digest = await read.verifier.read_fingerprint(session, offset)
        require(digest == sha256(image[offset:offset+0x4000]).digest(), 'Current baseline differs')
        record['blocks'].append(dict(offset=offset, sha256=digest.hex()))
        if (index+1) % 16 == 0:
            persist()
    read.verifier.check_blocks(record['blocks'], image)
    record['before_auth'] = await read.status_snapshot(session)
    require(trace.admit_challenge(record['before_auth']) == record['pin_before'], 'PIN preference changed before auth')
    raw = await session.service(4664, 22)
    require(len(raw) == 16, 'Four initial auth counters required')
    record['attempts_before'] = list(struct.unpack('<4I', raw))
    record['blocked_before'] = await session.auth_block_getter(1)
    record['blocked_seconds_before'] = await session.auth_block_getter(2)
    trace.admit_auth_readiness(record['attempts_before'], record['blocked_before'], record['blocked_seconds_before'])
    matching_key(image, key)
    trace.durable_claim(claim, dict(run=str(run), plan_sha256=plan_digest,
                                   scope='One fresh matched-key Service login/logout; no PIN/settings/FW/reset/motion or replay'))
    record['authentication_claimed'] = True
    persist()
    challenge = await session.service(4664, 10, b'\2')
    require(len(challenge) == 36 and int.from_bytes(challenge[:4], 'little') == 2,
            'Fresh key2 challenge required; no signature sent')
    signature = key.sign(challenge[4:], padding.PKCS1v15(), hashes.SHA256())
    del challenge
    session.expected_signature = signature
    require(await session.service(4664, 11, signature) == b'\1', 'Service signature rejected; no retry')
    del signature
    session.expected_signature = None
    require(await session.service(4664, 0) == b'\2', 'Service role not verified')
    record['service_role_verified'] = True
    persist()


async def capture(run, record, image, key):
    persist = lambda: trace.save(run/'result.json', record)
    matching_key(image, key)
    async with read.BleakClient(read.BLEDevice(read.address(), 'AM440 iQ', None), timeout=12, pair=False,
                               winrt={'use_cached_services': False, 'address_type': 'public'}) as client:
        session = LoginSession(client, record, persist)
        await client.start_notify(read.READ, session.receive)
        try:
            await asyncio.sleep(10)
            await authenticate_fixed(session, run, record, persist, image, key, claim=CLAIM,
                                     plan_digest=sha256(PLAN.read_bytes()).hexdigest())
        finally:
            if session.signature_sent:
                try:
                    role = await session.service(4664, 0)
                    require(role in (b'\0', b'\2'), 'Unexpected cleanup role')
                    if role == b'\2':
                        await session.service(4664, 15)
                    require(await session.service(4664, 0) == b'\0', 'Public logout unverified')
                    record['public_logout_verified'] = True
                    raw = await session.service(4664, 22)
                    require(len(raw) == 16, 'Four final auth counters required')
                    record['attempts_after'] = list(struct.unpack('<4I', raw))
                    require(record['attempts_after'] == record['attempts_before'], 'Auth counters changed')
                    record['after'] = await read.status_snapshot(session)
                    require(trace.admit_challenge(record['after']) == record['pin_before'], 'PIN/state changed after auth')
                    record['identity_after'] = await read.identity_again(session, read.SERIAL)
                    record['pin_and_counters_unchanged'] = True
                except Exception as error:
                    record['cleanup_error_type'] = type(error).__name__
            await session.close_link()
            record['logical_link_close_verified'] = 'close_link_response' in session.report
            await client.stop_notify(read.READ)
            record['rpc_count'] = session.rpc_count
            persist()
    require(record.get('service_role_verified') and record.get('public_logout_verified')
            and record.get('pin_and_counters_unchanged') and record.get('logical_link_close_verified')
            and not record.get('metadata_overflow'), 'Fixed login diagnostic incomplete')
    record['status'] = 'FIXED_SERVICE_LOGIN_AND_PUBLIC_LOGOUT_VERIFIED_NO_PIN_OR_FIRMWARE'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute', action='store_true')
    args = parser.parse_args(argv)
    if not args.execute:
        trace.audit()
        print('OFFLINE_FIXED_LOGIN_DIAGNOSTIC_NO_HARDWARE')
        return 0
    image = preparation()
    key = service_key(KEY_SOURCE)
    matching_key(image, key)
    with read.NativeOperationGate(threading.Lock(), read.ReadOnlyJobs(read.APP_PRIVATE/'observations.sqlite3'), read.APP_PRIVATE/'native-activity.lock'):
        run = PRIVATE/('login-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
        run.mkdir()
        record = dict(status='FIXED_SERVICE_LOGIN_PENDING', blocks=[], firmware_actions=0, restart_commands=0,
                      motion_requests=0, pin_requests=0, baseline_sha256=read.archive.BASE_SHA,
                      plan_sha256=sha256(PLAN.read_bytes()).hexdigest())
        try:
            asyncio.run(asyncio.wait_for(capture(run, record, image, key), timeout=180))
            code = 0
        except Exception as error:
            record.update(status='FIXED_SERVICE_LOGIN_STOPPED_NO_RETRY', error_type=type(error).__name__)
            code = 1
        trace.save(run/'result.json', record)
        print(json.dumps(dict(status=record['status'], run=str(run), error_type=record.get('error_type'))))
        return code


if __name__ == '__main__':
    raise SystemExit(main())
