import json
from pathlib import Path
import tempfile
import unittest

import immutable_install_result as h


class ImmutableReceipt(unittest.TestCase):
    def test_pending_updates_finish_once_and_terminal_rewrite_is_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / 'result.json'
            h.save(file, dict(status='pending', stage=False))
            h.save(file, dict(status='pending', stage=True))
            terminal = dict(status=next(iter(h.TERMINAL)), stage=True, pairs=[(1, 2)])
            h.save(file, terminal)
            before = file.read_bytes()
            h.save(file, terminal)
            self.assertEqual(file.read_bytes(), before)
            with self.assertRaises(RuntimeError):
                h.save(file, dict(terminal, reviewed=True))
            self.assertEqual(file.read_bytes(), before)
            h.save(file.with_name('review.json'), dict(terminal, reviewed=True))

    def test_corrupt_existing_result_is_never_overwritten(self):
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / 'result.json'
            file.write_text('preserve invalid result')
            with self.assertRaises(json.JSONDecodeError):
                h.save(file, dict(status='pending'))
            self.assertEqual(file.read_text(), 'preserve invalid result')


if __name__ == '__main__':
    unittest.main(verbosity=2)
