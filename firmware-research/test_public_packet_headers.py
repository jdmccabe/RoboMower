import json
import struct
import unittest

from ble_status import frame
from public_packet_headers import metadata, close_event


class Headers(unittest.TestCase):
    def test_public_counter_reply_is_typed_and_width_checked(self):
        body = b'\1\4' + struct.pack('<HHBH4I', 4664, 22, 0, 16, 5, 4, 5, 5)
        row = metadata(frame(123, body), 'receive')
        self.assertEqual(row['public_attempt_counters'], [5, 4, 5, 5])
        self.assertEqual(row['operation'], [4664, 22])
        self.assertNotIn('public_attempt_counters', metadata(frame(123, body[:-1]), 'receive'))

    def test_other_payloads_including_signature_and_challenge_are_excluded(self):
        secret = b'not-for-logs'.ljust(256, b'Z')
        for minor in (10, 11):
            packet = frame(123, b'\0\5' + struct.pack('<HHH', 4664, minor, len(secret)) + secret)
            row = metadata(packet, 'send')
            self.assertNotIn('not-for-logs', json.dumps(row))
            self.assertNotIn(secret.hex(), json.dumps(row))
            self.assertEqual(row['declared_payload_bytes'], 256)

    def test_control_close_request_and_reply_have_different_channel_offsets(self):
        channel = 0x4C474338
        request = frame(0, b'\2' + struct.pack('<I', channel), 0)
        response = frame(0, b'\3\0' + struct.pack('<I', channel), 0)
        self.assertEqual(close_event(request, channel), 'peer_close_request')
        self.assertEqual(close_event(response, channel), 'close_acknowledged')
        self.assertIsNone(close_event(response, channel + 1))
        self.assertEqual(metadata(response, 'receive')['controlled_channel'], channel)

    def test_helpers_are_strict_and_have_no_hardware_entrypoint(self):
        for raw, direction in ((b'', 'receive'), (bytes(12), 'other'), (bytearray(12), 'send')):
            with self.assertRaises(ValueError): metadata(raw, direction)
        packet = frame(1, b'\x08\x01', 0)
        self.assertEqual(metadata(packet, 'send')['header_checksum'], packet[9])


if __name__ == '__main__':
    unittest.main()
