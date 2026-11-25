import json
import unittest
from unittest.mock import patch

import logging_collector_finalization as h


class Finalization(unittest.TestCase):
    def test_acceptance_explicitly_retains_the_record_loss_and_never_contacts_hardware(self):
        with patch.object(h.review.execution.host.physical.read, 'BleakClient', side_effect=AssertionError('Hardware')):
            result = h.accepted()
        self.assertEqual(result['target_sha256'], h.review.execution.install.DIAG_SHA)
        self.assertEqual(result['original_result_preservation'], 'FAILED_LOCAL_CLOSE_WRAPPER_OVERWROTE_FILE')
        self.assertFalse(result['original_result_bytes_recovered'])
        self.assertTrue(result['stage_retirement_acknowledged'])

    def test_a_second_clear_cannot_be_hidden_by_the_saved_failure_label(self):
        raw = h.h.REVIEW.read_bytes()
        original = json.loads

        def changed(value, *args, **kwargs):
            result = original(value, *args, **kwargs)
            if value == raw:
                result['outgoing_rpc_counts']['4842/2'] = 2
            return result

        with patch.object(h.json, 'loads', side_effect=changed), self.assertRaises(RuntimeError):
            h.evidence()

    def test_unverified_final_public_close_is_refused(self):
        raw = h.FINAL.read_bytes()
        original = json.loads

        def changed(value, *args, **kwargs):
            result = original(value, *args, **kwargs)
            if value == raw:
                result['close_verified'] = False
            return result

        with patch.object(h.json, 'loads', side_effect=changed), self.assertRaisesRegex(RuntimeError, 'Fresh final public'):
            h.evidence()
