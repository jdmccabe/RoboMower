import unittest
from unittest.mock import patch

import logging_collector_review as h


class Review(unittest.TestCase):
    def test_current_followup_must_match_full_target_and_unchanged_startup_rules(self):
        with patch.object(h.execution.host.physical.read, 'BleakClient', side_effect=AssertionError('Hardware')):
            record, spec = h.h.reviewed()
        self.assertEqual(spec['after_sha'], h.execution.install.DIAG_SHA)
        self.assertEqual(len(record['after_blocks']), 128)
        self.assertTrue(h.h.policy.accepted(record['startup_classification']))
        self.assertFalse(record.get('stage_retirement_acknowledged', False))

    def test_unknown_startup_is_refused_even_with_full_current_image(self):
        with patch.object(h.h.policy, 'classify', return_value=dict(kind='UNEXPLAINED_STARTUP_SEQUENCE')):
            with self.assertRaises(RuntimeError):
                h.h.reviewed()
