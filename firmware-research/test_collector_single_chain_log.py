"""Regression for the saved log whose native rows have no sequence field."""
import gzip
import json
from pathlib import Path
import unittest

import cbor2
import collector_recording_trial as trial
import collector_single_chain_log as log


class SingleChainLogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        claim = json.loads((trial.PRIVATE / 'log-read-attempt.json').read_bytes())
        cls.raw = (Path(claim['run']) / 'channel8.cbor.gzip').read_bytes()
        assert trial.sha(cls.raw) == '137f08ad7c3d862468667c808f0be3bd6f72e4642d8486fabf98f332b43faeff'

    def test_accepts_eleven_complete_stopped_samples_and_retains_unknown_sequence(self):
        summary = log.verify(self.raw, 11)
        self.assertEqual((summary['samples'], summary['stopped_samples'], summary['responses_per_sample']), (11, 11, 8))
        self.assertFalse(summary['native_sequence_counter_present'])
        self.assertEqual((summary['minimum_raw_ms_step'], summary['maximum_raw_ms_step']), (5015, 5016))

    def test_refuses_incomplete_target_and_any_bad_row(self):
        with self.assertRaisesRegex(ValueError, 'sample count'):
            log.verify(self.raw, 12)
        for changed in ('clock', 'motion', 'responses'):
            doc, _ = log.decoder.gzip_document(self.raw)
            row = doc['recordings'][1]
            responses = row['rsp'][0]['a']['s']
            if changed == 'clock':
                row['ms'] = doc['recordings'][0]['ms']
            elif changed == 'motion':
                responses[4586 << 16 | 2] = b'\5'
            else:
                responses.pop(next(iter(responses)))
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                log.verify(gzip.compress(cbor2.dumps(doc), mtime=0), 11)


if __name__ == '__main__':
    unittest.main(verbosity=2)
