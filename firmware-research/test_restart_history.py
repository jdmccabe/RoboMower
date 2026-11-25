"""Offline CPU checks: preserve reset evidence, never call the physical mower."""
import struct
import unittest

import inspect_restart_history as history


class RestartHistory(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.image, cls.model = history.load()

    def test_dispatches_are_advanced_only(self):
        found = history.dispatch_evidence(self.image, self.model)
        self.assertEqual(len(found), 3)
        self.assertEqual(found['LogMCUResetFlagsStatus']['operation'], [4562, 5])

    def test_logger_logs_each_nonzero_byte_in_order_and_clears_every_word(self):
        bank = bytes([0x09, 0, 0x21, 0x41, 0, 0x81]) + bytes(73) + b'\x11'
        vm = history.HistoryFixture(self.image, bank)
        vm.call(history.LOG_AND_CLEAR)
        self.assertEqual(vm.bank(), bytes(80))
        self.assertEqual(vm.logs, [
            {'ordinal': 0, 'value': 0x09, 'source_line': 133},
            {'ordinal': 1, 'value': 0x21, 'source_line': 145},
            {'ordinal': 2, 'value': 0x41, 'source_line': 151},
            {'ordinal': 3, 'value': 0x81, 'source_line': 139},
            {'ordinal': 4, 'value': 0x11, 'source_line': 151},
        ])
        self.assertEqual(vm.writes, [(history.BANK+n, 4, 0, 0x0804285e) for n in range(0, 80, 4)])

    def test_empty_second_log_does_not_mean_no_resets_occurred(self):
        vm = history.HistoryFixture(self.image, b'\x21' + bytes(79))
        vm.call(history.LOG_AND_CLEAR)
        vm.logs.clear()
        vm.writes.clear()
        vm.call(history.LOG_AND_CLEAR)
        self.assertEqual(vm.logs, [])
        self.assertEqual(len(vm.writes), 20)

    def test_get_restart_reason_is_only_the_boot_request_magic(self):
        for magic in (0, 1, 0xa5a5, 0xa5a4, 0xffff):
            for csr in (0, 0x20000000, 0x40000000, 0xfe000000):
                vm = history.HistoryFixture(self.image, csr=csr)
                vm.cpu.mem_write(0x20000000, struct.pack('<H', magic))
                self.assertEqual(vm.call(history.GET_REASON), int(magic == 0xa5a5))
                self.assertEqual(vm.writes, [])

    def test_count_uses_only_the_complement_checked_ram_counter(self):
        for count, complement in ((0, 0xffff), (1, 0xfffe), (65535, 0), (123, 123), (1, 0)):
            vm = history.HistoryFixture(self.image, csr=0x40000000)
            vm.cpu.mem_write(history.COUNT_RAM, struct.pack('<HH', count, complement))
            self.assertEqual(vm.call(history.GET_COUNT), count if count ^ complement == 0xffff else 0)
            self.assertEqual(vm.writes, [])

    def test_append_preserves_prior_history_for_each_byte_position(self):
        for used in (0, 1, 2, 3, 4, 39, 78, 79):
            bank = bytes([0x11])*used + bytes(80-used)
            vm = history.HistoryFixture(self.image, bank, csr=0x20000000)
            vm.call(history.APPEND)
            self.assertEqual(vm.bank(), bank[:used] + b'\x21' + bank[used+1:])
            self.assertEqual(len(vm.writes), 2)  # Backup-write enable and one word.
            self.assertEqual(bytes(vm.cpu.mem_read(history.CSR, 4)), struct.pack('<I', 0x20000000))

    def test_full_bank_is_not_overwritten(self):
        bank = b'\x11'*80
        vm = history.HistoryFixture(self.image, bank, csr=0x40000000)
        vm.call(history.APPEND)
        self.assertEqual(vm.bank(), bank)
        self.assertEqual(vm.writes, [(history.BACKUP_WRITE_ACCESS, 4, 1, 0x0800375c)])

    def test_flag_bits_and_occupancy_marker_through_append_then_logger(self):
        for csr in (0, 0x01000000, 0x02000000, 0x04000000, 0x08000000,
                    0x10000000, 0x20000000, 0x40000000, 0x80000000, 0xfe000000):
            vm = history.HistoryFixture(self.image, csr=csr)
            vm.call(history.APPEND)
            self.assertEqual(vm.bank()[0], ((csr >> 24) | 1) & 0xff)
            vm.call(history.LOG_AND_CLEAR)
            self.assertEqual(vm.bank(), bytes(80))
            self.assertEqual(len(vm.logs), 1)
            self.assertEqual(vm.logs[0]['value'], ((csr >> 24) | 1) & 0xff)

    def test_saved_failed_startup_stays_unaccepted(self):
        result = history.saved_startup()
        self.assertFalse(result['startup_accepted'])
        self.assertEqual(len(result['main_starts']), 2)
        self.assertEqual(result['reset_history_log_entries'], [])
        self.assertEqual(result['classification']['reason'], 'Missing ordered config_cycle_request')


if __name__ == '__main__':
    unittest.main(verbosity=2)
