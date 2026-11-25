"""Check the authenticated fixed-file path without Wi-Fi or a mower."""
import json
import struct
import unittest
from unittest.mock import Mock

from ble_status import frame
import wifi_saved_collector_log as transfer


class WifiSavedLogTests(unittest.TestCase):
    def test_native_identity_reply_matches_channel_transaction_operation_and_width(self):
        conn = Mock()
        wire = transfer.SavedWire(conn, Mock(), deadline=100)
        wire.channel = 18
        response = b'\1\2' + struct.pack('<HHBH', 4664, 0, 0, 1) + b'\0'
        wire.receive = Mock(side_effect=[frame(19, response), frame(18, response)])
        self.assertEqual(wire.identity(4664, 0), (0, b'\0'))
        request = frame(18, b'\0\2' + struct.pack('<HHH', 4664, 0, 0))
        conn.sendall.assert_called_once_with(request)
        with self.assertRaises(RuntimeError):
            wire.identity(4664, 4, b'\0\0')
        with self.assertRaises(RuntimeError):
            wire.rpc(4826, 5, b'')
        with self.assertRaises(RuntimeError):
            wire.rpc(4826, 2, b'\0\0\1\1\1' + transfer.split.capture.paths[0].encode() + b'\0')
        conn.sendall.assert_called_once()

    def test_authentication_is_one_fresh_challenge_and_does_not_record_secrets(self):
        wire = Mock()
        signature = b's' * 256
        key = Mock()
        key.sign.return_value = signature
        challenge = b'c' * 32
        wire.identity.side_effect = [(0, struct.pack('<I', 123456789)), (0, b'\0'),
                                     (0, struct.pack('<4I', 1, 1, 1, 1)), (0, struct.pack('<I', 2) + challenge),
                                     (0, b'\1'), (0, b'\2')]
        report = {}
        transfer.authenticate(wire, key, report)
        self.assertEqual(report['lan_login_level_verified'], 2)
        self.assertEqual(key.sign.call_args.args[0], challenge)
        self.assertEqual(wire.identity.call_args_list[4].args, (4664, 11, signature))
        self.assertNotIn(challenge.hex(), json.dumps(report))
        self.assertNotIn(signature.hex(), json.dumps(report))

    def test_bad_challenge_or_refused_login_never_allows_file_read(self):
        for challenge, reply in ((bytes(36), b'\1'), (struct.pack('<I', 2) + b'c' * 32, b'\0')):
            wire = Mock()
            wire.identity.side_effect = [(0, struct.pack('<I', 123456789)), (0, b'\0'),
                                         (0, struct.pack('<4I', 1, 1, 1, 1)), (0, challenge), (0, reply)]
            key = Mock()
            key.sign.return_value = b's' * 256
            report = {}
            with self.assertRaises(RuntimeError):
                transfer.authenticate(wire, key, report)
            with self.assertRaises(RuntimeError):
                transfer.read_saved(wire, {}, report)
            wire.rpc.assert_not_called()
            self.assertLessEqual(key.sign.call_count, 1)

    def test_closed_file_requires_all_bytes_expected_hash_and_eof(self):
        raw, _ = transfer.split.twelve.first_log()
        path = transfer.split.capture.paths[0]
        expected = dict(path=path, bytes=len(raw), sha256=transfer.sha(raw), samples=11)
        chunks = [raw[offset:offset + 128] for offset in range(0, len(raw), 128)]
        for fault in (None, 'wrong_hash', 'extra_data'):
            wire = Mock()
            handle = b'\1\0\0\0'
            wire.rpc.side_effect = [(0, handle), *((0, struct.pack('<I', len(part)) + part) for part in chunks),
                                    (0, bytes(4) if fault != 'extra_data' else b'\1\0\0\0z'), (0, b'')]
            trusted = dict(expected, sha256='0' * 64) if fault == 'wrong_hash' else expected
            if fault:
                with self.assertRaises(RuntimeError):
                    transfer.read_saved(wire, trusted, {'lan_login_level_verified': 2})
            else:
                self.assertEqual(transfer.read_saved(wire, trusted, {'lan_login_level_verified': 2}), raw)
            self.assertEqual(wire.rpc.call_args_list[0].args, (4826, 2, b'\0\1\0\0\0' + path.encode() + b'\0'))
            self.assertEqual(wire.rpc.call_args_list[-1].args, (4826, 3, handle))
            self.assertEqual({call.args[1] for call in wire.rpc.call_args_list}, {2, 3, 4})


if __name__ == '__main__':
    unittest.main(verbosity=2)
