import unittest
from unittest.mock import Mock, patch

import logging_network_managed as h


class CloseReopen(unittest.TestCase):
    def test_explicit_close_reopens_the_same_link_as_public_and_closes_it(self):
        wire = Mock()
        wire.identity.return_value = 0, b'\0'
        report = {}
        h.retire_link(wire, report)
        self.assertEqual(wire.close_main_link.call_count, 2)
        wire.handshake.assert_called_once_with()
        wire.identity.assert_called_once_with(4664, 0)
        self.assertEqual(report, dict(authenticated_link_close_acknowledged=True,
            same_link_reopened_public=True, public_link_close_acknowledged=True))

    def test_persistent_authority_is_refused_and_default_is_offline(self):
        wire = Mock()
        wire.identity.return_value = 0, b'\2'
        with self.assertRaises(RuntimeError):
            h.retire_link(wire, {})
        self.assertEqual(wire.close_main_link.call_count, 1)
        with patch.object(h.trial.provision.login.read, 'BleakClient', side_effect=AssertionError('Hardware')):
            self.assertEqual(h.trial.main([]), 0)


if __name__ == '__main__':
    unittest.main(verbosity=2)
