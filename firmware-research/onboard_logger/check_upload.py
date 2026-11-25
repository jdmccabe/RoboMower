"""Exercise the standalone ARM sender against the real PC store."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import hmac
from http.client import HTTPSConnection
import json
from pathlib import Path
import ssl
import struct
from tempfile import TemporaryDirectory
from threading import Thread

from check_arm import ArmCore, OUT, RAM, ROOT, STACK
from app.server.onboard_frame import frame_id
from app.server.onboard_journal import SEGMENT_HEADER, recover_segment
from app.server.onboard_protocol import COUNTERS_UNCERTAIN, encode_ack, decode_batch, encode_batch, encode_record
from app.server.onboard_receiver import MEDIA_TYPE, server
from app.server.onboard_store import DeviceProfile, OnboardStore


BATCH = RAM + 0x100
PENDING = RAM + 0x200
DEVICE = RAM + 0x400
SESSION = RAM + 0x420
KEY = RAM + 0x440
REPLY = RAM + 0x460
END = RAM + 0x510
FRAME = RAM + 0x520
ROWS = RAM + 0x8000
ACK_BYTES = 160
PENDING_BYTES = 164
PACKET_LIMIT = 12432
DEVICE_ID, SESSION_ID = bytes(range(1, 17)), bytes(range(17, 33))
FIXTURE_KEY = bytes(range(65, 97))
BATCH_FORMAT = struct.Struct('<4IQQIB3x')


class UploadArm(ArmCore):
    def source(self, rows, next_sequence, lost_total, flags=0, *, device=DEVICE_ID, session=SESSION_ID):
        self.mem_write(ROWS, b''.join(rows))
        self.mem_write(DEVICE, device)
        self.mem_write(SESSION, session)
        self.mem_write(KEY, FIXTURE_KEY)
        self.mem_write(BATCH, BATCH_FORMAT.pack(ROWS, DEVICE, SESSION, KEY,
                                               next_sequence, lost_total, len(rows), flags))

    def prepare(self, capacity=PACKET_LIMIT, *, valid_input=True):
        regions = ((PENDING, PENDING + PENDING_BYTES), (OUT, OUT + PACKET_LIMIT)) if valid_input else ()
        return self.call('rmlu_prepare', PENDING, BATCH, OUT, capacity, writes=regions,
                         instructions=3_000_000, timeout_us=2_000_000)

    def packet(self):
        size, = struct.unpack('<I', self.mem_read(PENDING + ACK_BYTES, 4))
        assert 240 <= size <= PACKET_LIMIT
        return bytes(self.mem_read(OUT, size))

    def acknowledge(self, ack, expected_end=None):
        sentinel = 0xfdecba9876543210
        self.mem_write(END, struct.pack('<Q', sentinel))
        self.mem_write(REPLY, ack)
        allowed = () if expected_end is None else ((END, END + 8),)
        result = self.call('rmlu_acknowledged', PENDING, REPLY, len(ack), END, writes=allowed)
        actual, = struct.unpack('<Q', self.mem_read(END, 8))
        assert (result, actual) == ((0, sentinel) if expected_end is None else (1, expected_end))


@contextmanager
def receiver(port, store, profiles, tls):
    host = server('127.0.0.1', port, store, profiles, tls_context=tls)
    thread = Thread(target=host.serve_forever, kwargs={'poll_interval': 0.05}, daemon=True)
    thread.start()
    try:
        yield host.server_port
    finally:
        host.shutdown()
        thread.join(3)
        host.server_close()
        assert not thread.is_alive(), 'Receiver did not exit'


def tls_retry(build, tls_files, packet, device):
    cert, key = tls_files
    server_tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_tls.load_cert_chain(cert, key)
    client_tls = ssl.create_default_context(cafile=str(cert))
    der = ssl.PEM_cert_to_DER_cert(cert.read_text(encoding='ascii'))
    expected_pin = hashlib.sha256(der).digest()
    profiles = {device: DeviceProfile('tls-fixture', FIXTURE_KEY)}

    def send(port, pin):
        connection = HTTPSConnection('127.0.0.1', port, context=client_tls, timeout=3)
        try:
            connection.connect()
            observed = hashlib.sha256(connection.sock.getpeercert(binary_form=True)).digest()
            if not hmac.compare_digest(observed, pin):
                raise ssl.SSLError('Receiver certificate pin differs')
            connection.request('POST', '/upload/v1', body=packet, headers={'Content-Type': MEDIA_TYPE})
            with connection.getresponse() as response:
                assert response.status == 200 and response.getheader('Content-Type') == MEDIA_TYPE
                assert response.getheader('Content-Length') == str(ACK_BYTES)
                return response.read(ACK_BYTES + 1)
        finally:
            connection.close()

    with TemporaryDirectory(dir=build) as directory:
        database = Path(directory) / 'onboard.sqlite3'
        store = OnboardStore(database)
        with receiver(0, store, profiles, server_tls) as port:
            try:
                send(port, bytes(32))
            except ssl.SSLError as error:
                assert 'pin differs' in str(error)
            else:
                raise AssertionError('An unexpected certificate pin accepted an upload')
            assert store.summary('tls-fixture')['records'] == 0
            lost_ack = send(port, expected_pin)
            assert store.summary('tls-fixture')['records'] == 8

        # Withhold the first ACK from the ARM sender and take the endpoint down.
        try:
            send(port, expected_pin)
        except ConnectionRefusedError:
            pass
        else:
            raise AssertionError('Receiver was expected to be offline')

        reopened = OnboardStore(database)
        with receiver(port, reopened, profiles, server_tls):
            ack = send(port, expected_pin)
        assert ack == lost_ack and reopened.summary('tls-fixture')['records'] == 8
        return ack


def check(build, tls_files=None):
    manifest = json.loads((build / 'manifest.json').read_text())
    for name, digest in manifest['source_sha256'].items():
        path = ROOT.parents[1] / 'app/server/onboard_protocol.py' if name == 'onboard_protocol.py' else ROOT / name
        assert hashlib.sha256(path.read_bytes()).hexdigest() == digest, 'Stale build ' + name
    arm = UploadArm(build)
    valid_origins = ((0, 0), (450000000, 120000000), (450000001, 120000000),
                     (123456789, -1234567890), (-900000000, 1800000000))
    invalid_origins = ((900000001, 0), (-900000001, 0), (0, 1800000001), (0, -1800000001))
    for latitude, longitude in valid_origins:
        result = arm.call('rmlu_frame_id', latitude & 0xffffffff, longitude & 0xffffffff, FRAME,
                          writes=((FRAME, FRAME + 16),))
        assert result == 1 and bytes(arm.mem_read(FRAME, 16)) == frame_id(latitude, longitude)
    sentinel = bytes(range(16))
    arm.mem_write(FRAME, sentinel)
    for latitude, longitude in invalid_origins:
        result = arm.call('rmlu_frame_id', latitude & 0xffffffff, longitude & 0xffffffff, FRAME)
        assert result == 0 and bytes(arm.mem_read(FRAME, 16)) == sentinel

    for count, first, flags in ((1, 0, 0), (7, 21, COUNTERS_UNCERTAIN), (128, 2**64 - 129, 0)):
        arm.mem_write(PENDING, bytes(PENDING_BYTES))
        rows = tuple(encode_record(sequence=first + i, monotonic_ms=i * 613, x_mm=-5000 + i,
                                   pitch_tenths=-127, blade_rpm=1930) for i in range(count))
        end = first + count
        arm.source(rows, end, 0, flags)
        assert arm.prepare() == 0, f'Native packet failed for {count} records'
        packet = arm.packet()
        assert packet == encode_batch(DEVICE_ID, SESSION_ID, rows, end, 0, FIXTURE_KEY, flags=flags)
        batch = decode_batch(packet, lambda _: FIXTURE_KEY)
        ack = encode_ack(batch, FIXTURE_KEY)
        assert bytes(arm.mem_read(PENDING, ACK_BYTES)) == ack
        arm.acknowledge(ack, end)
        for offset in (5, 24, 72, 88, 124, 128, 159):
            changed = bytearray(ack)
            changed[offset] ^= 1
            arm.acknowledge(bytes(changed))
        arm.acknowledge(ack[:-1])
        arm.acknowledge(ack + b'\0')

    # Retry a committed batch after losing the ACK and reopening the PC store.
    # The native packet comes from a saved C journal fixture, not live sensors.
    segment = (build / 'golden-segment.bin').read_bytes()
    _, _, _, _, device, session, *_ = SEGMENT_HEADER.unpack_from(segment)
    sealed = recover_segment(segment, device)
    assert sealed.sealed and len(sealed.records) == 8
    end = sealed.first + len(sealed.records)
    arm.mem_write(PENDING, bytes(PENDING_BYTES))
    arm.source(sealed.records, sealed.next_sequence, sealed.lost_total, device=device, session=session)
    assert arm.prepare() == 0
    packet = arm.packet()
    original = bytes(arm.mem_read(PENDING, PENDING_BYTES))
    with TemporaryDirectory(dir=build) as directory:
        database = Path(directory) / 'onboard.sqlite3'
        profiles = {device: DeviceProfile('arm-fixture', FIXTURE_KEY)}
        lost_reply, first = OnboardStore(database).accept(packet, profiles)
        assert first['new_records'] == 8
        # The next producer state can change while the network is unavailable.
        # A pending attempt cannot replace the retained packet or expected ACK.
        arm.source(sealed.records, sealed.next_sequence + 1, sealed.lost_total, device=device, session=session)
        assert arm.prepare(valid_input=False) == 2
        assert arm.packet() == packet and bytes(arm.mem_read(PENDING, PENDING_BYTES)) == original
        reopened = OnboardStore(database)
        ack, repeat = reopened.accept(arm.packet(), profiles)
        assert repeat == {'new_records': 0, 'duplicate_records': 8}
        assert ack == lost_reply and reopened.summary('arm-fixture')['records'] == 8
        arm.acknowledge(ack, end)

    if tls_files:
        arm.acknowledge(tls_retry(build, tls_files, arm.packet(), device), end)

    # A genuine ACK for different content with the same exclusive end fails.
    altered = tuple(sealed.records[:-1]) + (encode_record(sequence=end - 1, monotonic_ms=2**32),)
    other = encode_batch(device, session, altered, sealed.next_sequence, sealed.lost_total, FIXTURE_KEY)
    arm.acknowledge(encode_ack(decode_batch(other, lambda _: FIXTURE_KEY), FIXTURE_KEY))

    # No packet becomes eligible after malformed data or insufficient capacity.
    arm.mem_write(PENDING, bytes(PENDING_BYTES))
    arm.acknowledge(ack)
    good = (encode_record(sequence=6, monotonic_ms=1000), encode_record(sequence=7, monotonic_ms=1001))
    for bad in ((good[0], encode_record(sequence=8, monotonic_ms=1001)),
                (good[0], encode_record(sequence=7, monotonic_ms=999)),
                (good[0], good[1][:-1] + bytes([good[1][-1] ^ 1]))):
        arm.source(bad, 9, 0)
        assert arm.prepare(valid_input=False) == 1
    arm.source(good, 8, 0)
    assert arm.prepare(capacity=335, valid_input=False) == 1
    assert bytes(arm.mem_read(PENDING, PENDING_BYTES)) == bytes(PENDING_BYTES)
    return {'status': 'ARM_UPLOAD_AND_PC_RETRY_VERIFIED_OFFLINE',
            'compiled_blob_sha256': hashlib.sha256(arm.text).hexdigest(), 'arm_calls': arm.calls,
            'maximum_packet_bytes': PACKET_LIMIT, 'pending_bytes': PENDING_BYTES,
            'frame_identity_cases': len(valid_origins) + len(invalid_origins),
            'observed_stack_bytes': STACK - arm.stack_low, 'retry_duplicate_records': 8,
            'pinned_loopback_tls_retry_verified': tls_files is not None,
            'scope': 'Standalone ARM framing, PC SQLite and optional host TLS. Mower socket and TLS bindings remain unqualified.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build', type=Path, required=True)
    parser.add_argument('--tls-cert', type=Path)
    parser.add_argument('--tls-key', type=Path)
    args = parser.parse_args()
    build = args.build.resolve(strict=True)
    private = ROOT.parent / 'private/onboard-logging-20261103'
    if not build.is_relative_to(private.resolve()):
        raise ValueError('Expected a private offline build')
    tls_files = None
    if args.tls_cert or args.tls_key:
        if not args.tls_cert or not args.tls_key:
            parser.error('Both loopback TLS fixture files are required')
        tls_files = tuple(path.resolve(strict=True) for path in (args.tls_cert, args.tls_key))
        if not all(path.is_relative_to(build) for path in tls_files):
            raise ValueError('TLS fixture files must be under the private build directory')
    output = build / ('upload-check-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ') + '.json')
    try:
        result = check(build, tls_files)
    except Exception as error:
        output.write_text(json.dumps({'status': 'FAILED', 'error': str(error)}, indent=2) + '\n')
        raise
    output.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps({**result, 'report': str(output)}))


if __name__ == '__main__':
    main()
