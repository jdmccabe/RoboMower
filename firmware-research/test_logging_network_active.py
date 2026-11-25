from collections import deque
import struct
import time
import unittest
from unittest.mock import patch

import logging_network_active as h
from ble_status import frame, valid_frame


class Connection:
    def __init__(self, version='40.16_Main-App-P21NA_112.3'):
        channel = struct.pack('<I', 0x4C474338)
        raw = version.encode() + b'\0'
        self.replies = deque((frame(0, b'\x15' + channel, 0),
            frame(0x4C474338, b'\x09\1\1', 0),
            frame(0x4C474338, b'\1\1' + struct.pack('<HHBH', 96, 0, 0, len(raw)) + raw)))
        self.sent = []

    def sendall(self, raw):
        self.sent.append(raw)

    def recv(self, count):
        return self.replies.popleft() if self.replies else b''


class ProtocolBoundary(unittest.TestCase):
    def wire(self, connection):
        server = type('Fixture', (), dict(record=lambda *_args, **_kw: None))()
        return h.ActiveWire(connection, server, time.monotonic() + 20)

    def test_main_link_creation_protocol_and_version_before_any_authentication(self):
        conn = Connection()
        wire = self.wire(conn)
        wire.handshake()
        self.assertEqual(len(conn.sent), 3)
        self.assertTrue(all(valid_frame(p) for p in conn.sent))
        self.assertEqual(conn.sent[0][10:-2], b'\x14' + struct.pack('<II', 0x4C474338, 40) + b'Main\0')
        self.assertEqual(conn.sent[-1][10:-2], b'\0\1' + struct.pack('<HHH', 96, 0, 0))
        with self.assertRaises(RuntimeError):
            wire.rpc(4826, 5, b'write')

    def test_wrong_version_and_wrong_link_are_refused_before_challenge(self):
        for mismatch in ('version', 'link'):
            conn = Connection('wrong' if mismatch == 'version' else '40.16_Main-App-P21NA_112.3')
            if mismatch == 'link':
                conn.replies[0] = frame(0, b'\x15' + struct.pack('<I', 7), 0)
            with self.subTest(mismatch=mismatch), self.assertRaises(RuntimeError):
                self.wire(conn).handshake()
            self.assertTrue(all(p[10] in (0x14, 8, 0) for p in conn.sent))
            self.assertFalse(any(p[8] == 1 and p[12:14] == struct.pack('<H', 4664) for p in conn.sent))

    def test_default_cannot_connect_to_hardware(self):
        with patch.object(h.trial.provision.login.read, 'BleakClient', side_effect=AssertionError('Hardware')):
            self.assertEqual(h.trial.main([]), 0)


if __name__ == '__main__':
    unittest.main(verbosity=2)
