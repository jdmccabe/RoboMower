"""Fixed native framing, public image gate and data-only import, no mower I/O."""
from collections import deque
from hashlib import sha256
from pathlib import Path
import struct
import tempfile
import unittest

from .collector_link import DataLink, FrameStream, TOKEN, VERSION, deliver, frame
from .collector_protocol import encode_file, encode_ack, decode_file
from .collector_store import CollectorProfile, CollectorStore
from .test_collector_delivery import DEVICE, KEY, MID, SERIAL, native_file


class NativePeer:
    """In-memory TCP peer; optionally dispatch custom RPCs to a compiled ARM VM."""
    channel = 0x80280201

    def __init__(self, image, data_rpc=None):
        self.image, self.data_rpc = image, data_rpc
        self.queue = deque([frame(0, b'\0' + struct.pack('<I', self.channel), 0)])
        self.parser = FrameStream()
        self.operations = []
        self.wrong_hash = None
        self.version = VERSION
        self.serial = SERIAL
        self.login = 0
        self.closed = False
        self.drop_ack = False
        self.ack_sent = False
        self.partial = b''
        self.packet_limit_on_connect = False
        self.close_result = 1
        self.late_control = None
        self.ask_backend_registration = False

    def settimeout(self, value):
        assert value == 0.5

    def sendall(self, data):
        packets = self.parser.feed(data)
        assert len(packets) == 1
        packet = packets[0]
        channel, linked, body = int.from_bytes(packet[4:8], 'little'), packet[8], packet[10:-2]
        if linked == 0:
            if channel == 0 and len(body) == 14 and body[0] == 0x14:
                self.channel = int.from_bytes(body[1:5],'little')
                assert body[5:] == struct.pack('<I',40)+b'Main\0' and 0 < self.channel < 0x80000000
                self.queue.append(frame(0,b'\x15'+struct.pack('<I',self.channel),0))
                if self.packet_limit_on_connect:
                    self.queue.append(frame(0,b'\x1c'+struct.pack('<I',self.channel),0))
            elif channel == self.channel and body == b'\x08\1':
                self.queue.append(frame(channel, b'\x09\1\1', 0))
            elif channel == 0 and body == b'\1\1'+struct.pack('<I',0x80280201):
                self.remote_endpoint_accepted = True
                self.queue.append(frame(0x80280201,b'\x08\1',0))
            elif channel == 0x80280201 and body == b'\x09\1\1':
                self.remote_protocol_selected = True
                self.queue.append(frame(0,b'\x1c'+struct.pack('<I',0x80280201),0))
                if self.ask_backend_registration:
                    self.queue.append(frame(0x80280201,b'\0\0'+struct.pack('<HHH',4098,0,4)+struct.pack('<I',self.serial)))
            elif channel == 0 and body in (b'\x1d'+struct.pack('<II',self.channel,2048),b'\x1d'+struct.pack('<II',0x80280201,2048)):
                pass
            elif channel == 0 and body == b'\2' + struct.pack('<I', self.channel):
                self.queue.append(frame(0, b'\3'+bytes([self.close_result]) + struct.pack('<I', self.channel), 0))
                self.closed = True
            else:
                raise AssertionError('Unexpected native control frame')
            return
        if channel == 0x80280201 and body[:6] == b'\1\0'+struct.pack('<HH',4098,0):
            assert body == b'\1\0'+struct.pack('<HH',4098,0)+b'\1\0\0'
            self.registration_refused = True
            return
        assert channel == self.channel and body[0] == 0
        major, minor, size = struct.unpack_from('<HHH', body, 2)
        arguments = body[8:]
        assert len(arguments) == size
        operation = (major, minor)
        self.operations.append((operation, arguments))
        if self.late_control and sum(op == (5826,1) for op,_ in self.operations) == 7:
            kind,self.late_control = self.late_control,None
            self.queue.append(frame(0,(b'\x1c'+struct.pack('<I',self.channel)) if kind == 'limit' else b'\0'+struct.pack('<I',0x80280201),0))
        code = 0
        if operation == (96, 0):
            answer = self.version
        elif operation == (4698, 10):
            answer = struct.pack('<I', self.serial)
        elif operation == (4664, 0):
            answer = bytes([self.login])
        elif operation == (6746, 5):
            assert arguments == b''
            answer = struct.pack('<I', 1797000000)
        elif operation == (4796, 0):
            assert arguments == b'\1'
            answer=struct.pack('<ii',193,0)
        elif operation == (5826, 1):
            assert arguments.startswith(b'\1\1\0cxu-fw-sha256-') and arguments[-1] == 0
            offset = int(arguments[-7:-1], 16)
            assert offset % 0x4000 == 0 and offset < 0x200000
            answer = b'\x20\0\0\0' + sha256(self.image[offset:offset + 0x4000]).digest()
            if self.wrong_hash == offset:
                answer = answer[:-1] + bytes([answer[-1] ^ 1])
        else:
            assert operation in ((4826, 4), (4826, 5)) and self.data_rpc is not None
            if operation == (4826, 5):
                self.ack_sent = True
                if self.drop_ack:
                    return  # Simulated connection loss before the MCU sees this ACK.
            code, answer = self.data_rpc(operation, arguments)
        self.queue.append(frame(channel, b'\1' + body[1:6] + bytes([code]) + struct.pack('<H', len(answer)) + answer))

    def recv(self, capacity):
        if not self.partial:
            if not self.queue:
                return b''
            self.partial = self.queue.popleft()
        # Fragment every response, including checksums, across TCP reads.
        count = min(capacity, 13, len(self.partial))
        raw, self.partial = self.partial[:count], self.partial[count:]
        return raw


class FileSource:
    def __init__(self, files, *, device=DEVICE, key=KEY, serial=SERIAL):
        self.files = files
        self.key = key
        self.index = 0
        self.packets = [encode_file(device, serial, number, raw, key) for number, raw in files.items()]
        self.cursor = 0xFFFFFFFF

    def __call__(self, operation, arguments):
        assert arguments[:4] == struct.pack('<I', TOKEN)
        if operation == (4826, 4):
            _, packed = struct.unpack('<2I', arguments)
            offset, maximum = packed & 0xffff, packed >> 16
            assert 0 < maximum <= 240
            pending = self.packets[self.index] if self.index < len(self.packets) else None
            size = len(pending) - 148 if pending else 0
            status = (3 if pending else 4, 0, list(self.files)[self.index] if pending else self.cursor,
                      size, size, self.cursor, len(pending) if pending else 0, int(self.index > 0))
            body = struct.pack('<9I', *status, offset) + (pending[offset:offset + maximum] if pending else b'')
            return 0, struct.pack('<I', len(body)) + body
        _, action = struct.unpack_from('<II', arguments)
        assert action == 140 and len(arguments) == 148
        packet = decode_file(self.packets[self.index], lambda _: self.key)
        assert arguments[8:] == encode_ack(packet, self.key)
        self.cursor = list(self.files)[self.index]
        self.index += 1
        return 0, struct.pack('<I', 140)


class CollectorLinkTests(unittest.TestCase):
    def setUp(self):
        self.image = bytes(range(256)) * 8192
        self.root = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1] / 'private/test-workspaces')
        self.addCleanup(self.root.cleanup)
        self.store = CollectorStore(Path(self.root.name) / 'inbox.sqlite3')
        self.profiles = {DEVICE: CollectorProfile(MID, SERIAL, KEY)}

    def test_main_link_is_explicit_and_optional_packet_limit_is_not_required(self):
        for request_limit in (False,True):
            peer = NativePeer(self.image,FileSource({})); peer.packet_limit_on_connect = request_limit
            link = DataLink(peer); link.handshake(); link.verify(SERIAL,self.image); link.close()
            self.assertTrue(peer.closed)
            self.assertTrue(any(row['opcode'] == 0x15 for row in link.control_metadata))
            self.assertTrue(peer.remote_protocol_selected)

    def test_clock_is_read_only_and_requires_verified_image(self):
        peer=NativePeer(self.image,FileSource({}))
        link=DataLink(peer)
        link.handshake()
        with self.assertRaises(ValueError):link.read_clock()
        link.verify(SERIAL,self.image)
        clock=link.read_clock()
        self.assertEqual(clock['local_seconds'],1797000000)
        self.assertLessEqual(clock['started_utc_ms'],clock['finished_utc_ms'])
        self.assertEqual(link.read_cutter_offset(),[193,0])
        with self.assertRaises(ValueError):link._rpc(6746,6,bytes(4))
        self.assertFalse(any(op==(6746,6) for op,args in peer.operations))
        link.close()

    def test_native_false_close_result_is_not_reported_as_success(self):
        peer = NativePeer(self.image,FileSource({})); peer.close_result = 0
        link = DataLink(peer); link.handshake()
        with self.assertRaises(ValueError): link.close()

    def test_last_reply_diagnostic_contains_headers_without_payload(self):
        import json,time
        secret = b'PRIVATE_PAYLOAD_MUST_NOT_BE_SAVED'
        peer = NativePeer(self.image); peer.queue.clear()
        peer.queue.append(frame(7,b'\1\4'+struct.pack('<HHBH',4826,4,0,len(secret))+secret))
        link = DataLink(peer); link.receive(time.monotonic()+1)
        self.assertEqual(link.last_received_metadata['operation'],[4826,4])
        self.assertEqual(link.last_received_metadata['payload_bytes'],len(secret))
        self.assertNotIn('PRIVATE',json.dumps(link.last_received_metadata))

    def test_backend_registration_is_refused_without_success_challenge_or_credentials(self):
        peer = NativePeer(self.image,FileSource({})); peer.ask_backend_registration = True
        link = DataLink(peer); link.handshake(); link.verify(SERIAL,self.image); link.close()
        self.assertTrue(peer.registration_refused)
        self.assertEqual(link.remote_rpc_rejections[0]['operation'],[4098,0])
        self.assertEqual(link.remote_rpc_rejections[0]['result'],1)

    def test_short_public_session_can_leave_backend_request_unanswered_without_login(self):
        peer = NativePeer(self.image,FileSource({12:native_file()})); peer.ask_backend_registration = True
        link = DataLink(peer,seconds=25,defer_backend_registration=True)
        result = deliver(link,SERIAL,self.image,self.store,self.profiles,max_files=1)
        self.assertEqual(result['new_samples'],12)
        self.assertTrue(peer.closed and link.image_verified)
        self.assertFalse(getattr(peer,'registration_refused',False))
        self.assertEqual(link.remote_rpc_rejections,[])
        self.assertEqual(link.deferred_backend_requests[0]['operation'],[4098,0])
        self.assertFalse(link.deferred_backend_requests[0]['reply_sent'])
        self.assertFalse(any(op in ((4664,4),(4664,10),(4664,11),(4098,0),(4098,1)) for op,_ in peer.operations))

    def test_unanswered_backend_request_requires_short_budget_and_cannot_repeat(self):
        import time
        peer = NativePeer(self.image)
        with self.assertRaises(ValueError): DataLink(peer,seconds=26,defer_backend_registration=True)
        peer.queue.clear(); link = DataLink(peer,seconds=25,defer_backend_registration=True)
        link.channel = 1; link.remote_endpoints.add(0x80280201)
        request = frame(0x80280201,b'\0\0'+struct.pack('<HHH',4098,0,4)+bytes(4))
        peer.queue.extend((request,request))
        with self.assertRaises(ValueError): link.receive_payload(time.monotonic()+1)
        self.assertEqual(len(link.deferred_backend_requests),1)
        self.assertEqual(link.sent,0)

    def test_delayed_packet_limit_or_pc_link_announcement_during_seventh_hash_is_serviced(self):
        for kind in ('limit','announcement'):
            peer = NativePeer(self.image,FileSource({})); peer.late_control = kind
            if kind == 'announcement': peer.queue.clear()  # Deferred, not repeated.
            link = DataLink(peer); link.handshake(); link.verify(SERIAL,self.image); link.close()
            self.assertTrue(link.image_verified)
            self.assertEqual(sum(op == (5826,1) for op,_ in peer.operations),128)
            if kind == 'limit': self.assertTrue(link.packet_limit_replied)
            else: self.assertTrue(peer.remote_endpoint_accepted)

    def test_busy_read_after_successful_ack_retries_only_the_read(self):
        source = FileSource({12: native_file()})
        operations=[];refusals=0
        def busy_after_ack(operation, arguments):
            nonlocal refusals
            operations.append(operation)
            if operation==(4826,4) and source.cursor==12 and refusals<2:
                refusals+=1
                return 1,b''
            return source(operation, arguments)
        result=deliver(DataLink(NativePeer(self.image,busy_after_ack)),SERIAL,self.image,self.store,self.profiles)
        self.assertEqual(result['new_samples'],12)
        self.assertEqual(refusals,2)
        self.assertEqual(operations.count((4826,5)),1)
        self.assertEqual(source.cursor,12)

    def test_busy_read_has_a_fixed_bound_and_other_failures_do_not_retry(self):
        for reply,expected in [((1,b''),3),((2,b''),1),((1,b'bad'),1)]:
            calls=[]
            def refused(operation, arguments):
                calls.append(operation);return reply
            link=DataLink(NativePeer(self.image,refused));link.handshake();link.image_verified=True
            with self.assertRaises(ValueError):link.get()
            self.assertEqual(calls,[(4826,4)]*expected)

    def test_read_timeout_does_not_retry_or_repeat_an_ack(self):
        calls=[]
        def timeout(operation, arguments):
            calls.append(operation);raise TimeoutError('No reply')
        link=DataLink(NativePeer(self.image,timeout));link.handshake();link.image_verified=True
        with self.assertRaises(TimeoutError):link.get()
        self.assertEqual(calls,[(4826,4)])

    def test_fragmented_link_imports_multiple_files_and_closes_without_login(self):
        source = FileSource({12: native_file(), 13: native_file(range(12, 24))})
        peer = NativePeer(self.image, source)
        result = deliver(DataLink(peer), SERIAL, self.image, self.store, self.profiles)
        self.assertEqual(result, dict(files=2, new_files=2, new_samples=24, duplicate_files=0, empty=True))
        self.assertTrue(peer.closed)
        self.assertEqual(source.cursor, 13)
        self.assertEqual(sum(operation == (5826, 1) for operation, _ in peer.operations), 128)
        self.assertEqual({operation for operation, _ in peer.operations},
                         {(96, 0), (4698, 10), (4664, 0), (5826, 1), (4826, 4), (4826, 5)})

    def test_lost_ack_and_pc_reopen_preserve_data_and_repeat_import_once(self):
        source = FileSource({12: native_file()})
        peer = NativePeer(self.image, source)
        peer.drop_ack = True
        with self.assertRaises(EOFError):
            deliver(DataLink(peer), SERIAL, self.image, self.store, self.profiles)
        self.assertTrue(peer.ack_sent)
        self.assertEqual(source.cursor, 0xFFFFFFFF)
        reopened = CollectorStore(self.store.path)
        result = deliver(DataLink(NativePeer(self.image, source)), SERIAL, self.image, reopened, self.profiles)
        self.assertEqual(result, dict(files=1, new_files=0, new_samples=0, duplicate_files=1, empty=True))
        self.assertEqual(len(reopened.saved_logs(MID, SERIAL)['files']), 1)

    def test_wrong_serial_login_or_one_hash_stops_before_custom_data(self):
        for field, value in (('serial', SERIAL + 1), ('login', 1), ('wrong_hash', 0x1FC000)):
            with self.subTest(field=field):
                peer = NativePeer(self.image, FileSource({12: native_file()}))
                setattr(peer, field, value)
                with self.assertRaises(ValueError):
                    deliver(DataLink(peer), SERIAL, self.image, self.store, self.profiles)
                self.assertFalse(any(operation[0] == 4826 for operation, _ in peer.operations))

    def test_unverified_data_login_and_other_commands_are_refused_locally(self):
        peer = NativePeer(self.image)
        link = DataLink(peer)
        for function, args in ((link.get, ()), (link.acknowledge, (bytes(140),)),
                               (link._rpc, (4664, 4, bytes(4))), (link._rpc, (4804, 2, bytes(16)))):
            with self.assertRaises(ValueError):
                function(*args)
        self.assertEqual(peer.operations, [])

    def test_checksum_and_pending_file_change_never_get_acknowledged(self):
        original = frame(7, b'abc')
        broken = bytearray(original)
        broken[-2] ^= 1
        with self.assertRaises(ValueError):
            FrameStream().feed(broken)
        source = FileSource({12: native_file()})
        calls = 0
        def changed(operation, arguments):
            nonlocal calls
            code, raw = source(operation, arguments)
            calls += operation == (4826, 4)
            if calls == 2:
                raw = raw[:12] + struct.pack('<I', 13) + raw[16:]
            return code, raw
        peer = NativePeer(self.image, changed)
        with self.assertRaises(ValueError):
            deliver(DataLink(peer), SERIAL, self.image, self.store, self.profiles)
        self.assertFalse(peer.ack_sent)
        self.assertEqual(self.store.saved_logs(MID, SERIAL)['files'], [])


if __name__ == '__main__':
    unittest.main()
