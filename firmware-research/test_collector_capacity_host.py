"""Validate the read-only host scope and fixed resource reply offline."""
import struct
import unittest

import collector_capacity_trial as trial


class CapacityHostTests(unittest.TestCase):
    def test_reader_allows_fixed_getters_only_and_two_samples(self):
        probe = trial.reader(trial.reuse_trial().adapter())
        for operation in trial.RESOURCE_GETTERS + trial.STATUS_GETTERS:
            probe.audit(operation, b'')
            self.assertEqual(probe.GLOBALS.count(operation), 2)
            with self.assertRaises(RuntimeError):
                probe.audit(operation, b'\0')
        for operation in ((4804, 2), (4804, 3), (5612, 1), (5412, 8), (4562, 0), (4842, 1), (4826, 5)):
            with self.assertRaises(RuntimeError):
                probe.audit(operation, b'')

    def test_ewarm_and_slot_reply_requires_matching_layout_and_counters(self):
        reply = trial.capacity.REPLY.pack(4000, 3, 20, 3900, 3000, 1000, 32, 25, 1, 0x401)
        result = trial.decode(trial.capacity.CAPACITY, reply)
        self.assertEqual((result['ewarm_free'], result['free_links']), (1000, 9))
        for invalid in (reply[:29], reply[:28] + b'\x18' + reply[29:], reply[:29] + b'\0' + reply[30:],
                        reply[:30] + b'\0\x08'):
            with self.assertRaises(RuntimeError):
                trial.decode(trial.capacity.CAPACITY, invalid)

    def test_scheduler_result_bounds(self):
        for fields in ((83968, 744, 744), (83968, 0, 0)):
            self.assertEqual(trial.decode(trial.capacity.SCHEDULER, struct.pack('<III', *fields))['free'], fields[1])
        for fields in ((0, 0, 0), (100, 101, 10), (100, 50, 51)):
            with self.assertRaises(RuntimeError):
                trial.decode(trial.capacity.SCHEDULER, struct.pack('<III', *fields))

    def test_summary_checks_stationary_state_and_logout_and_marks_unstable_links(self):
        resource = [{'occupied_link_mask': 1}, {'occupied_link_mask': 1}]
        readings = ([2, 5], [0, 0], [0, 0], [1, 1], [{}, {}], resource)
        getters = [dict(operation=list(op), decoded=value)
                   for op, values in zip(trial.STATUS_GETTERS + trial.RESOURCE_GETTERS, readings)
                   for value in values]
        record = dict(final_login_level=0, getters=getters)
        self.assertTrue(trial.summarize(record)['link_occupancy_matched'])
        resource[1]['occupied_link_mask'] = 2
        self.assertFalse(trial.summarize(record)['link_occupancy_matched'])
        getters[0]['decoded'] = 1
        with self.assertRaises(RuntimeError):
            trial.summarize(record)
        getters[0]['decoded'] = 2
        with self.assertRaises(RuntimeError):
            trial.summarize(dict(record, final_login_level=2))

    def test_distinct_pair_and_fresh_owner_flags(self):
        runner = trial.reuse_trial().adapter()
        for mode in trial.SPECS:
            self.assertNotEqual(runner.bundle(mode)['name'], trial.snapshot.SPECS[mode][0])
            self.assertEqual(runner.claim(mode).parent, trial.PRIVATE)
        for action in ('--upload', '--execute', '--capture'):
            with self.assertRaisesRegex(RuntimeError, 'Fresh owner-ready'):
                trial.main([action])


if __name__ == '__main__':
    unittest.main(verbosity=2)
