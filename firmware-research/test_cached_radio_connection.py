from pathlib import Path
import unittest
from unittest.mock import patch

import cached_radio_connection as h


class Scope(unittest.TestCase):
    def test_new_claim_and_existing_policy_only(self):
        self.assertEqual(h.host.CLAIM.parent,h.current.host.PRIVATE/'connection')
        self.assertIs(h.host.ScopedFirewall,h.original.ExistingPythonAllowance)
        self.assertIs(h.host.ConnectionSession.exchange,h.waiting_exchange)

    def test_preparation_refuses_unaccepted_diagnostic_before_connection(self):
        with patch.object(h.current,'preparation'), \
             patch.object(h.reviewed,'accepted',side_effect=RuntimeError('Not accepted')), \
             patch.object(h,'previous_prepared',side_effect=AssertionError('No listener')):
            with self.assertRaisesRegex(RuntimeError,'Not accepted'):
                h.prepared({'bind':'192.168.50.10','client_network':'192.168.1.0/24','port':59747})


if __name__=='__main__':unittest.main()
