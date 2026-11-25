"""Compare the tick against the compiled native debug-data producer."""
import struct
import unittest

import prepare_logging_cycle as patch
import logging_collector_workers as workers
from test_logging_collector import Maintenance, native, arm


class NativeCycles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.before = workers.candidate(workers.before.read_bytes())
        cls.image = patch.build(cls.before)

    def test_tick_uses_the_independent_native_debug_total_not_a_fixture_alias(self):
        for cycles, decoy in ((1, 99), (11, 0), (12, 0), (24, 3), (0xfffffff0, 1)):
            with self.subTest(cycles=cycles, decoy=decoy):
                vm = Maintenance(self.image, decoy, level=3)
                vm.cpu.mem_write(patch.controller.CONTEXT + 0xE2C, struct.pack('<II', 45, cycles))
                vm.cpu.reg_write(arm.UC_ARM_REG_R6, patch.controller.CONTEXT)
                vm.cpu.reg_write(arm.UC_ARM_REG_R4, native.OUTPUT)
                start, end = patch.NATIVE_COUNTER_SLICE
                # These unchanged producer instructions copy success/cycle
                # fields into the real debug-data reply layout. The fixture
                # does not substitute an offset in the consumer under test.
                vm.cpu.emu_start(start | 1, end, count=10)
                self.assertEqual(vm.cpu.reg_read(arm.UC_ARM_REG_PC), end)
                successes, native_total = struct.unpack('<II', bytes(vm.cpu.mem_read(native.OUTPUT, 8)))
                self.assertEqual(successes, 45)
                status, raw = vm.request()
                receipt = workers.patch.profile.receipt(raw)
                self.assertEqual(status, 0)
                self.assertEqual(receipt['collector_cycle'], native_total)
                self.assertEqual(receipt['flush_requested'], native_total > 0 and native_total % 12 == 0)
                self.assertEqual(receipt['login_level'], 3)

    def test_old_image_reproduces_the_live_zero_cycle_and_missing_flush(self):
        vm = Maintenance(self.before, 0, level=3)
        vm.cpu.mem_write(patch.controller.CONTEXT + 0xE30, struct.pack('<I', 12))
        status, raw = vm.request()
        receipt = workers.patch.profile.receipt(raw)
        self.assertEqual(status, 0)
        self.assertEqual(receipt['collector_cycle'], 0)
        self.assertFalse(receipt['flush_requested'])
        self.assertEqual(vm.posts, [])

    def test_only_the_load_and_footer_change_and_other_images_refuse(self):
        changed = [i for i, (a, b) in enumerate(zip(self.before, self.image)) if a != b]
        self.assertTrue(changed)
        self.assertTrue(all(patch.LOW - patch.controller.FLASH <= i < patch.HIGH - patch.controller.FLASH
                            or 0x1FFF08 <= i < 0x1FFF10 for i in changed))
        with self.assertRaises(ValueError):
            patch.build(workers.before.read_bytes())


if __name__ == '__main__':
    unittest.main(verbosity=2)
