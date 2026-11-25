"""Offline wire-fixture checks for the version-only Wi-Fi probe."""
import struct
import unittest
from datetime import datetime, timezone
import json
from pathlib import Path
import socket
import threading

from ble_status import frame
from wifi_link_probe import VersionConversation, FrameStream, VersionServer


class ProbeTests(unittest.TestCase):
    def start(self):
        conversation = VersionConversation()
        channel = 0x80280201
        replies = conversation.accept(frame(0, b'\0' + struct.pack('<I', channel), 0))
        self.assertEqual(replies, [frame(0, b'\x01\x01' + struct.pack('<I', channel), 0),
                                   frame(channel, b'\x08\x01', 0)])
        return conversation, channel

    def test_recorded_mower_hello_and_fixed_getter(self):
        conversation, channel = self.start()
        self.assertEqual(conversation.accept(frame(channel, b'\x09\x01\x01', 0)),
                         [frame(channel, b'\0\x01' + struct.pack('<HHH', 96, 0, 0))])
        version = b'40.16_Main-App-P21NA_112.3\0'
        response = b'\x01\x01' + struct.pack('<HHBH', 96, 0, 0, len(version)) + version
        self.assertEqual(conversation.accept(frame(channel, response)), [])
        self.assertEqual(conversation.version, version[:-1].decode())
        self.assertTrue(conversation.done)

    def test_invalid_crc_rejected_before_transmission(self):
        conversation = VersionConversation()
        packet = bytearray.fromhex('02fd0d000000000000630001022880fb03')
        packet[-2] ^= 1
        with self.assertRaises(ValueError):
            conversation.accept(bytes(packet))

    def test_wrong_channel_and_failed_handshake_never_send_getter(self):
        conversation, channel = self.start()
        self.assertEqual(conversation.accept(frame(channel + 1, b'\x09\x01\x01', 0)), [])
        with self.assertRaises(ValueError):
            conversation.accept(frame(channel, b'\x09\0\x01', 0))

    def test_getter_transaction_and_method_must_match(self):
        conversation, channel = self.start()
        conversation.accept(frame(channel, b'\x09\x01\x01', 0))
        for transaction, major in ((2, 96), (1, 4842)):
            payload = bytes((1, transaction)) + struct.pack('<HHBH', major, 0, 0, 1) + b'X'
            self.assertEqual(conversation.accept(frame(channel, payload)), [])
        self.assertFalse(conversation.done)

    def test_stream_handles_arbitrary_fragmentation_and_coalescing(self):
        first = frame(0, b'\0\x01\x02\x28\x80', 0)
        second = frame(0x80280201, b'\x09\x01\x01', 0)
        stream, actual = FrameStream(), []
        for byte in first + second:
            actual.extend(stream.feed(bytes((byte,))))
        self.assertEqual(actual, [first, second])

    def test_stream_rejects_unframed_or_oversized_input(self):
        for data in (b'wrong', b'\x02\xfd\xff\xff' + b'x' * 10):
            with self.assertRaises(ValueError):
                FrameStream().feed(data)

    def test_native_packet_limit_question_is_answered_once_for_own_link(self):
        conversation, channel = self.start()
        query = frame(0, b'\x1c' + struct.pack('<I', channel), 0)
        self.assertEqual(conversation.accept(query), [frame(0, b'\x1d' + struct.pack('<II', channel, 2048), 0)])
        self.assertEqual(conversation.accept(query), [])
        self.assertEqual(conversation.accept(frame(0, b'\x1c' + struct.pack('<I', channel + 1), 0)), [])


class LoopbackTests(unittest.TestCase):
    def exercise(self, bad_checksum=False):
        run = Path(__file__).resolve().parent / 'private/wireless-update-20261024' / (
            'version-loopback-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
        run.mkdir()
        server = VersionServer(run, '127.0.0.1', 0, client_ip='127.0.0.1', seconds=5)
        worker = threading.Thread(target=server.serve)
        worker.start()
        self.assertTrue(server.ready.wait(2))
        channel = 0x80280201
        try:
            with socket.create_connection(('127.0.0.1', server.port), timeout=2) as client:
                hello = bytearray.fromhex('02fd0d000000000000630001022880fb03')
                if bad_checksum:
                    hello[-2] ^= 1
                client.sendall(hello[:2])
                client.sendall(hello[2:])
                if bad_checksum:
                    self.assertEqual(client.recv(1), b'')
                else:
                    stream, replies = FrameStream(), []
                    while len(replies) < 2:
                        chunk = client.recv(4096)
                        self.assertTrue(chunk)
                        replies.extend(stream.feed(chunk))
                    self.assertEqual(replies, [frame(0, b'\x01\x01' + struct.pack('<I', channel), 0),
                                               frame(channel, b'\x08\x01', 0)])
                    client.sendall(frame(0, b'\x1c' + struct.pack('<I', channel), 0)
                                   + frame(channel, b'\x09\x01\x01', 0))
                    replies = []
                    while len(replies) < 2:
                        chunk = client.recv(4096)
                        self.assertTrue(chunk)
                        replies.extend(stream.feed(chunk))
                    self.assertEqual(replies, [frame(0, b'\x1d' + struct.pack('<II', channel, 2048), 0),
                                               frame(channel, b'\0\x01' + struct.pack('<HHH', 96, 0, 0))])
                    version = b'40.16_Main-App-P21NA_112.3\0'
                    client.sendall(frame(channel, b'\x01\x01' + struct.pack('<HHBH', 96, 0, 0, len(version)) + version))
                    self.assertEqual(client.recv(1), b'', 'Probe should finish after the version response')
        finally:
            server.stop.set()
            worker.join(3)
        self.assertFalse(worker.is_alive())
        return json.loads((run / 'version-result.json').read_text()), run

    def test_real_socket_version_exchange(self):
        result, run = self.exercise()
        self.assertEqual(result['status'], 'WIFI_VERSION_READ_VERIFIED')
        self.assertEqual(result['sent_frames'], 4)

    def test_real_socket_bad_crc_sends_nothing(self):
        result, run = self.exercise(bad_checksum=True)
        self.assertEqual(result['status'], 'VERSION_READ_NOT_VERIFIED')
        self.assertEqual((run / 'version-tx.bin').read_bytes(), b'')


if __name__ == '__main__':
    unittest.main(verbosity=2)
