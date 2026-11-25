import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import logging_startup_review as scope
h=scope.h


class Review(unittest.TestCase):
    def test_all_callback_saves_preserve_failed_early_record(self):
        with tempfile.TemporaryDirectory() as d:
            parent=Path(d);p=parent/'result.json';p.write_bytes(b'original failure');review=parent/'review.json'
            with patch.object(h,'PARENT',parent),patch.object(h,'REVIEW',review):h.redirect_save(p,{'separate':True})
            self.assertEqual(p.read_bytes(),b'original failure')
            self.assertEqual(json.loads(review.read_text()),{'separate':True})

    def test_exact_new_target_and_current_minute_use_unchanged_startup_rules(self):
        original=(h.PARENT/'result.json').read_bytes();record,spec=h.reviewed()
        self.assertEqual(spec['after_sha'],scope.execution.install.DIAG_SHA)
        self.assertEqual(record['stable_version_checks'],12)
        self.assertEqual(record['startup_classification']['kind'],'AUTO_CONFIG_THREE_SECOND_POWER_CYCLE')
        self.assertTrue(h.policy.accepted(record['startup_classification']))
        self.assertFalse(h.policy.accepted({'kind':'UNEXPLAINED_STARTUP_SEQUENCE'}))
        self.assertEqual((h.PARENT/'result.json').read_bytes(),original)


if __name__=='__main__':unittest.main(verbosity=2)
