"""Offline file round-trip failure checks; no Bluetooth or mower access."""
import json
from pathlib import Path
import socket
import struct
import threading
import time
import unittest

from ble_status import frame
from wifi_link_probe import FrameStream
from wifi_file_probe import CONTENT, CONTENT_SHA, SIZE, Wire, round_trip

FILENAME = 'cxw-0123456789abcdef.tmp'


class Filesystem:
    def __init__(self, fault=None, limit=1024):
        self.fault, self.limit = fault, limit
        self.calls, self.files = [], {}
        self.handle, self.cursor, self.listed = None, 0, False
        self.write_calls = 0
        if fault == 'exists':
            self.files[FILENAME] = bytearray(b'preserve this existing file')

    def __call__(self, major, minor, data):
        self.calls.append((major, minor, data))
        if major == 4956 and minor == 0:
            return 0, struct.pack('<6Ii', 14_000_000, 13_900_000 if self.fault == 'space' else 1_600_000,
                                  448, 369, 3278, 4126, 0)
        assert major == 4826
        if minor == 0:
            return 0, b'\1'
        if minor == 1:
            return 0, b'\1\0\0\0\0'
        if minor == 26:
            return 0, struct.pack('<I', self.limit)
        if minor == 11:
            assert data == b'\0' + FILENAME.encode() + b'\0'
            self.listed = True
            return 0, b'LST0'
        if minor == 13:
            assert self.listed and data == b'LST0'
            if FILENAME in self.files:
                return 0, b'existing entry'
            return 1, b''
        if minor == 12:
            assert self.listed and data == b'LST0'
            self.listed = False
            return 0, b''
        if minor == 2:
            flags, path = data[:5], data[5:-1].decode()
            assert data[-1:] == b'\0' and path == FILENAME and self.handle is None
            assert flags in (b'\0\0\1\1\1', b'\0\1\0\0\0')
            if flags[2] == 1:
                assert path not in self.files
                self.files[path] = bytearray()
            self.handle, self.cursor = b'FIL0', 0
            return 0, self.handle
        if minor == 3:
            assert data == self.handle
            if self.fault == 'disconnect':
                raise EOFError('simulated disconnected peer')
            self.handle = None
            return 0, b''
        if minor == 5:
            assert data[:4] == self.handle
            count = int.from_bytes(data[4:8], 'little')
            assert count == len(data) - 8 and count <= self.limit
            self.write_calls += 1
            self.files[FILENAME].extend(data[8:])
            if self.fault in ('timeout', 'disconnect'):
                raise TimeoutError('simulated ambiguous write')
            return 0, struct.pack('<I', count - 1 if self.fault == 'short-write' else count)
        if minor == 4:
            assert data[:4] == self.handle and len(data) == 8
            count = int.from_bytes(data[4:], 'little')
            part = bytes(self.files[FILENAME][self.cursor:self.cursor + count])
            self.cursor += len(part)
            if self.fault == 'corrupt' and part:
                part = bytes([part[0] ^ 1]) + part[1:]
            return 0, struct.pack('<I', len(part)) + part
        if minor == 7:
            assert data == b'\0' + FILENAME.encode() + b'\0' and self.handle is None
            if self.fault == 'remove':
                return 1, b''
            del self.files[FILENAME]
            return 0, b''
        raise AssertionError((major, minor))


class RoundTripTests(unittest.TestCase):
    def test_full_size_content_and_removal(self):
        fs, report = Filesystem(), {}
        round_trip(fs, FILENAME, report)
        self.assertEqual(report['written_bytes'], SIZE)
        self.assertEqual(report['readback_sha256'], CONTENT_SHA)
        self.assertTrue(report['content_verified'] and report['cleanup_verified'])
        self.assertEqual(fs.files, {})
        self.assertIsNone(fs.handle)

    def test_existing_file_preserved(self):
        fs, report = Filesystem('exists'), {}
        before = bytes(fs.files[FILENAME])
        with self.assertRaisesRegex(RuntimeError, 'exists'):
            round_trip(fs, FILENAME, report)
        self.assertEqual(fs.files[FILENAME], before)
        self.assertFalse(any(m in (2, 5, 7) for a, m, d in fs.calls if a == 4826))
        self.assertFalse(fs.listed)

    def test_no_create_without_space_or_known_link_limit(self):
        for fs in (Filesystem('space'), Filesystem(limit=255), Filesystem(limit=4097)):
            with self.subTest(fault=fs.fault, limit=fs.limit), self.assertRaises(RuntimeError):
                round_trip(fs, FILENAME, {})
            self.assertFalse(any(m in (2, 5, 7) for a, m, d in fs.calls if a == 4826))

    def test_ambiguous_or_short_write_not_replayed_and_file_removed(self):
        for fault in ('short-write', 'timeout'):
            fs, report = Filesystem(fault), {}
            with self.subTest(fault=fault), self.assertRaises((RuntimeError, TimeoutError)):
                round_trip(fs, FILENAME, report)
            self.assertEqual(fs.write_calls, 1)
            self.assertTrue(report['cleanup_verified'])
            self.assertEqual(fs.files, {})

    def test_corrupt_readback_fails_and_removes_test_file(self):
        fs, report = Filesystem('corrupt'), {}
        with self.assertRaisesRegex(RuntimeError, 'content differs'):
            round_trip(fs, FILENAME, report)
        self.assertTrue(report['cleanup_verified'])
        self.assertNotIn('content_verified', report)
        self.assertEqual(fs.files, {})

    def test_disconnection_does_not_claim_cleanup_or_remove_open_file(self):
        fs, report = Filesystem('disconnect'), {}
        with self.assertRaises(TimeoutError):
            round_trip(fs, FILENAME, report)
        self.assertFalse(report['cleanup_verified'])
        self.assertTrue(report['cleanup_errors'])
        self.assertTrue(FILENAME in fs.files)
        self.assertFalse(any(m == 7 for a, m, d in fs.calls if a == 4826))

    def test_failed_removal_is_failure_even_after_verified_readback(self):
        fs, report = Filesystem('remove'), {}
        with self.assertRaisesRegex(RuntimeError, 'cleanup not verified'):
            round_trip(fs, FILENAME, report)
        self.assertTrue(report['content_verified'])
        self.assertFalse(report['cleanup_verified'])

    def test_only_random_reserved_name_allowed(self):
        for name in ('index.jbor', '../cxw-0123456789abcdef.tmp', 'cxw-X123456789abcdef.tmp'):
            fs = Filesystem()
            with self.subTest(name=name), self.assertRaises(RuntimeError):
                round_trip(fs, name, {})
            self.assertEqual(fs.calls, [])


class WireTests(unittest.TestCase):
    def test_fragmented_full_round_trip_and_transaction_wrap(self):
        self.exercise(256)

    def test_large_native_payloads_fit_framing_and_readback(self):
        self.exercise(2048)

    def exercise(self, limit):
        host, peer = socket.socketpair()
        errors, fs, report, records = [], Filesystem(limit=limit), {}, []
        channel = 0x80280201
        class Recorder:
            def record(self, **data):
                records.append(data)
        def serve_peer():
            stream = FrameStream()
            try:
                with peer:
                    peer.sendall(frame(0, b'\0' + struct.pack('<I', channel), 0))
                    while True:
                        chunk = peer.recv(4096)
                        if not chunk:
                            return
                        for packet in stream.feed(chunk):
                            p = packet[10:-2]
                            if packet[8] == 0:
                                if p[:1] == b'\1':
                                    assert p == b'\1\1' + struct.pack('<I', channel)
                                    continue
                                assert p == b'\x08\x01'
                                reply = frame(channel, b'\x09\x01\x01', 0)
                            else:
                                assert p[0] == 0
                                major, minor, length = struct.unpack('<HHH', p[2:8])
                                assert len(p) == length + 8
                                if major == 96:
                                    result, data = 0, b'40.16_Main-App-P21NA_112.3\0'
                                else:
                                    result, data = fs(major, minor, p[8:])
                                reply = frame(channel, bytes((1, p[1])) + struct.pack('<HHBH', major, minor, result, len(data)) + data)
                            peer.sendall(reply[:7])
                            peer.sendall(reply[7:])
            except Exception as error:
                errors.append(error)
        worker = threading.Thread(target=serve_peer)
        worker.start()
        try:
            host.settimeout(0.1)
            wire = Wire(host, Recorder(), time.monotonic() + 20)
            wire.handshake()
            round_trip(wire.rpc, FILENAME, report, before_cleanup=wire.begin_cleanup)
            self.assertTrue(report['cleanup_verified'])
            self.assertEqual(report['readback_sha256'], CONTENT_SHA)
            if limit == 256:
                self.assertGreater(wire.requests, 255)
            else:
                self.assertEqual(report['chunk_size'], 1800)
                self.assertLess(wire.requests, 255)
            self.assertLess(wire.requests, 1800)
        finally:
            host.close()
            worker.join(3)
        self.assertFalse(worker.is_alive())
        self.assertEqual(errors, [])
        self.assertEqual(fs.files, {})

    def test_non_file_operation_refused_before_send(self):
        class NoSocket:
            def sendall(self, data):
                raise AssertionError('No command should be transmitted')
        wire = Wire(NoSocket(), None, time.monotonic() + 5)
        for major, minor in ((4826, 14), (4842, 1), (5296, 0), (4826, 6)):
            with self.subTest(major=major, minor=minor), self.assertRaisesRegex(RuntimeError, 'allowlist'):
                wire.rpc(major, minor, b'')


if __name__ == '__main__':
    unittest.main(verbosity=2)
