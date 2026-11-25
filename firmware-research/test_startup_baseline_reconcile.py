from copy import deepcopy
import unittest

from startup_baseline_reconcile import reconcile


class Baseline(unittest.TestCase):
    def row(self, sequence, size=4000):
        return dict(size=size, crc32=0, type=0, created=0, modified=0,
                    path=f'LogMultiFile/debug_{sequence}.log.gzip')

    def test_identical_old_repeat_only_preserves_all_candidate_metadata_and_input(self):
        rows = [self.row(10), self.row(11), self.row(10), self.row(20)]
        before = deepcopy(rows)
        fixed, removed = reconcile(rows, 20)
        self.assertEqual(fixed, [rows[0], rows[1], rows[3]])
        self.assertEqual(removed, [rows[0]['path']])
        self.assertEqual(rows, before)
        fixed[0]['size'] = 1
        self.assertEqual(rows, before)

    def test_conflicting_current_or_unbounded_repeats_are_refused(self):
        for rows in ([self.row(10), self.row(10, 1)], [self.row(20), self.row(20)],
                     [self.row(21), self.row(21)], [self.row(10)] * 257):
            with self.assertRaises(ValueError): reconcile(rows, 20)
        row = self.row(10)
        row['size'] = True
        with self.assertRaises(ValueError): reconcile([row], 20)


if __name__ == '__main__':
    unittest.main()
