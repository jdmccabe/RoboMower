import unittest
from unittest.mock import Mock, patch
import struct

import logging_owner_connection as h


class Connection(unittest.TestCase):
    def test_reference_read_is_followed_only_by_ten_public_identity_reads(self):
        wire = Mock()
        wire.identity.return_value = (0, struct.pack('<I', 123456789))
        record = {}
        with patch.object(h, 'original_read', return_value=b'verified bytes') as read:
            self.assertEqual(h.held_read(wire, 'reference', record, sleep=lambda _: None, clock=lambda: 0), b'verified bytes')
        read.assert_called_once_with(wire, 'reference', record)
        self.assertEqual(wire.identity.call_count, 10)
        self.assertTrue(all(c.args == (4698, 10) for c in wire.identity.call_args_list))

    def test_default_never_opens_listener_or_bluetooth(self):
        with patch.object(h, 'execute', side_effect=AssertionError('Hardware')):
            self.assertEqual(h.main([]), 0)

    def test_reference_uses_accepted_bytes_without_rerunning_old_installers(self):
        with patch.object(h.tcp, 'witness', side_effect=AssertionError('Historical tools must not rerun')):
            expected = h.reference()
        self.assertEqual(expected['bytes'], 325)
        self.assertEqual(expected['sha256'], '832a38f9bb4d9743284dd60300455f540f7c44e0ec35a3c5452343ecd2d5062d')


if __name__ == '__main__':
    unittest.main()
