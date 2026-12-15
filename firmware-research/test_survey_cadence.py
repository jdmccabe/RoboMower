import struct
import unittest

from survey_cadence import SURVEY


class TimingTests(unittest.TestCase):
    def test_restart_padding_is_local_to_each_record(self):
        before = [bytes(84) for _ in range(12)]
        before[8] = struct.pack('<B3x3I3B64sx', 1, 5000, 0, 64, 1, 1, 1, b'Configs/RoboMowerTelemetry1')
        after = [r[:1] + b'pad' + r[4:83] + b'!' for r in before]
        fast, restore = SURVEY.settings_pair(before, after)
        self.assertEqual(fast, SURVEY.candidate(after[8]))
        self.assertEqual(restore, after[8])
        for index in range(12):
            changed = after.copy()
            changed[index] = bytes([after[index][0] ^ 1]) + after[index][1:]
            with self.assertRaises(ValueError):
                SURVEY.settings_pair(before, changed)
        with self.assertRaises(ValueError):
            SURVEY.settings_pair(before, after[:-1])

    def test_only_interval_changes(self):
        baseline = struct.pack('<B3x3I3B64sx', 1, 5000, 0, 64, 1, 1, 1, b'Configs/RoboMowerTelemetry1')
        candidate = SURVEY.candidate(baseline)
        self.assertEqual(candidate[:4] + candidate[8:], baseline[:4] + baseline[8:])
        self.assertEqual(struct.unpack_from('<I', candidate, 4), (2500,))
        for other in (candidate, baseline[:-1], bytes(84)):
            with self.assertRaises(ValueError):
                SURVEY.candidate(other)

    def test_limited_field_budget(self):
        available = dict(bytes_per_sample=3000, files_free=122, samples_free=1464, bytes_free=4392000)
        self.assertTrue(SURVEY.budget(60, **available)['fits'])
        for key in ('bytes_free', 'files_free', 'samples_free'):
            self.assertFalse(SURVEY.budget(60, **{**available, key: available[key]-1})['fits'])
        self.assertEqual(SURVEY.budget(60, **available)['nominal_unattended_ms'], 1860000)

    def test_exact_restore_with_native_padding_and_drift(self):
        original = struct.pack('<B3s3I3B64sB', 1, b'pad', 5000, 0, 64, 1, 1, 1,
                               b'Configs/RoboMowerTelemetry1', 255)
        fast = SURVEY.candidate(original)
        self.assertEqual(SURVEY.restore(original, fast), original)
        self.assertEqual(fast[1:4], b'pad')
        self.assertEqual(fast[-1], 255)
        for i in range(len(fast)):
            changed = fast[:i] + bytes([fast[i] ^ 1]) + fast[i+1:]
            with self.assertRaises(ValueError):
                SURVEY.restore(original, changed)
