import gzip
import struct
import unittest

import cbor2
import logging_collector_capture as h


def saved(cycles, *, omitted=None, bad_motor=False):
    recordings = []
    for index, cycle in enumerate(cycles):
        values = {}
        for op, width in h.EXPECTED.items():
            if op == omitted:
                continue
            raw = bytes(width)
            if op == h.profile.CONTROL:
                raw = struct.pack('<4I', 44, 1234567, cycle, 7 << 16)
            if op[0] == 5318 and bad_motor:
                raw = b'\1' + raw[1:]
            values[(op[0] << 16) | op[1]] = raw
        recordings.append(dict(st=12345678 + 5 * cycle, ms=100000 + 5015 * cycle,
                               rsp=[dict(ni=0, a={'s': values})]))
    return gzip.compress(cbor2.dumps(dict(swPkgVersion='', cfgPkgVersion='',
        nodes=[dict(ni=0, name='Main', type=40, swVersionString=h.native.VERSION)], recordings=recordings)))


class Capture(unittest.TestCase):
    def test_all_fields_and_native_identity_decode_without_field_or_cutting_credit(self):
        value = h.decode(saved([1, 2, 3]))
        self.assertEqual(value['summary']['complete_samples'], 3)
        self.assertTrue(value['summary']['continuity_verified'])
        self.assertEqual(value['summary']['minimum_raw_ms_step'], 5015)
        self.assertEqual(value['samples'][0]['boot_identity'], [44, 1234567])
        self.assertEqual(len(value['samples'][0]['values']), 14)
        self.assertFalse(value['summary']['field_mowing_verified'])
        self.assertFalse(value['summary']['absolute_time_qualified'])
        self.assertFalse(value['summary']['cutting_credit'])

    def test_missing_feedback_is_explicit_and_never_filled(self):
        value = h.decode(saved([1, 2], omitted=(5318, 7)))
        self.assertEqual(value['summary']['complete_samples'], 0)
        self.assertEqual(len(value['problems']), 2)
        self.assertFalse(value['summary']['continuity_verified'])
        self.assertNotIn('BladeMotorV2.GetMeasuredSpeed', value['samples'][0]['values'])

    def test_outage_gaps_repeat_and_bad_blade_selector_remain_visible(self):
        value = h.decode(saved([1, 2, 6, 6], bad_motor=True))
        self.assertTrue(any(p['kind'] == 'unexpected_blade_motor' for p in value['problems']))
        self.assertEqual(sum(g['kind'] == 'native_cycle_gap_or_repeat' for g in value['gaps']), 2)
        self.assertFalse(value['summary']['continuity_verified'])

    def test_duplicate_delivery_deduplicates_but_conflicts_and_unknown_identity_do_not_pass(self):
        first = h.decode(saved([1, 2]))
        self.assertEqual(h.join([first, first])['unique_identified_samples'], 2)
        second = h.decode(saved([1, 2], bad_motor=True))
        self.assertTrue(h.join([first, second])['conflicting_sample_identities'])
        unknown = h.decode(saved([3], omitted=h.profile.CONTROL))
        result = h.join([first, unknown])
        self.assertEqual(result['samples_without_identity'], 1)
        self.assertFalse(result['complete'])
