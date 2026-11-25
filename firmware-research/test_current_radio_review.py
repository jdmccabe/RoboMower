import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import current_radio_review as h


class Review(unittest.TestCase):
    def test_redirect_preserves_historical_failure_for_all_callbacks(self):
        with tempfile.TemporaryDirectory() as d:
            parent=Path(d);original=parent/'result.json';original.write_bytes(b'original failure')
            review=parent/'review.json'
            with patch.object(h,'PARENT',parent),patch.object(h,'REVIEW',review):
                h.redirect_save(original,{'updated':True})
            self.assertEqual(original.read_bytes(),b'original failure')
            self.assertEqual(json.loads(review.read_text()),{'updated':True})

    def test_current_capture_passes_existing_review_without_changing_failed_record(self):
        before=(h.PARENT/'result.json').read_bytes();record,spec=h.reviewed()
        self.assertEqual(record['startup_classification']['kind'],h.policy.KIND)
        self.assertEqual(spec['after_sha'],'c1a76b6e7f8c55b7542b2eb9c99e6808c2b27d9ccf7ae1db09c223c88fbd94bc')
        self.assertEqual((h.PARENT/'result.json').read_bytes(),before)


if __name__=='__main__':unittest.main()
