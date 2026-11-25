import unittest
from unittest.mock import patch

import logging_tls_review as h


class Scope(unittest.TestCase):
    def test_wrong_or_unexplained_startup_is_never_admitted(self):
        for kind, error in (('SINGLE_MAIN_START', 'BleakError: Not connected'),
                            ('UNEXPLAINED_STARTUP_SEQUENCE', 'BleakError: Not connected'),
                            ('AUTO_CONFIG_THREE_SECOND_POWER_CYCLE', 'TimeoutError: ')):
            value = dict(initial_error=error, startup_classification=dict(kind=kind))
            with patch.object(h, 'original_reviewed', return_value=(value, {})):
                with self.assertRaises(RuntimeError): h.reviewed()

    def test_owned_paths_and_exact_candidate_are_distinct_from_old_driver(self):
        self.assertEqual(h.h.PARENT.parent, h.execution.host.PRIVATE)
        self.assertEqual(h.h.FOLLOWUP.name, 'followup-logs-v2')
        self.assertNotEqual(h.h.REVIEW, h.h.PARENT / 'result.json')
        self.assertEqual(h.CYCLE_KINDS, {'AUTO_CONFIG_THREE_SECOND_POWER_CYCLE',
            'CONFIGURATION_CYCLE_THEN_LOGGED_STANDBY_AND_MAIN_START'})
        self.assertEqual(h.execution.install.DIAG_SHA,
            '96456a9008ca0c3cd5671cec80e01f01df8e160c3ea88eb766f1e391f0b52a0c')
        self.assertIn('Fresh full target verification', __import__('current_radio_review').__doc__)


if __name__ == '__main__':
    unittest.main()
