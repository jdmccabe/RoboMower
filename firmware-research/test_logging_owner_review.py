import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import logging_owner_review as module

h = module.h


class Review(unittest.TestCase):
    def test_archived_independent_current_target_passes_unchanged_native_classifier(self):
        record, spec = h.reviewed()
        self.assertEqual(spec['after_sha'], module.execution.install.DIAG_SHA)
        self.assertEqual(record['startup_classification']['kind'], 'AUTO_CONFIG_THREE_SECOND_POWER_CYCLE')
        self.assertEqual(record['stable_version_checks'], 12)
        self.assertEqual(len(record['after_blocks']), 128)
        self.assertNotEqual(record['status'], json.loads((h.PARENT / 'result.json').read_bytes())['status'])

    def test_captured_close_writer_targets_separate_phase_and_keeps_failure_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory)
            original = parent / 'result.json'
            original.write_bytes(b'{"status":"failed"}')
            review = parent / 'review.json'
            with patch.object(h, 'PARENT', parent), patch.object(h, 'REVIEW', review):
                h.redirect_save(original, {'status': 'review pending'})
            self.assertEqual(original.read_bytes(), b'{"status":"failed"}')
            self.assertEqual(json.loads(review.read_bytes()), {'status': 'review pending'})


if __name__ == '__main__':
    unittest.main()
