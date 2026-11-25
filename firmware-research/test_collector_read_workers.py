"""Fresh sector-5/23 ARM/MMIO tests, without keys, radios or physical flash.

Reuse the established peripheral fixture with explicit new target/erase bounds.
The actual new bytes execute; old sector-6/23 results earn no qualification here.
"""
import struct
import unittest

import prepare_collector_diagnostics as patch
import prepare_collector_read_workers as package
from test_ram_flash_worker import FlashVM, FLASH
from unicorn import arm_const as ar

BASE = patch.BASELINE.read_bytes()


class CollectorFlashVM(FlashVM):
    def __init__(self, payload, flash=BASE, **options):
        super().__init__(payload, flash, **options)

    def write(self, cpu, access, address, size, value, user):
        if FLASH <= address < FLASH + 0x200000:
            assert size == 2 and address % 2 == 0 and self.busy == 0
            assert any(FLASH + off <= address and address + size <= FLASH + off + 0x20000
                       for _, off in package.SECTORS), 'Write outside new fixed sectors'
            assert self.regs[0x40023C10] == 0x101
            assert not self.regs[0x40023C00] & 0x600
            before = bytes(cpu.mem_read(address, 2))
            new = (int.from_bytes(before, 'little') & value).to_bytes(2, 'little')
            if self.fault == 'program_error' and not self.programs:
                self.sr |= 0x80
            if self.fault == 'silent_drop' and not self.programs:
                new = before
            self.pending = (address, new)
            self.programs.append(address)
            self.busy = 2
            return
        if address == 0x40023C10 and value & 0x10000:
            assert size == 4 and self.busy == 0
            assert not self.regs[address] & 0x80000000 and not self.regs[0x40023C00] & 0x600
            assert not value & (4 | 0x8000)
            assert value in (0x1012A, 0x101DA), 'Unexpected new erase encoding'
            offset = 0x20000 if value == 0x1012A else 0x1E0000
            cpu.mem_write(FLASH + offset, b'\xff' * 0x20000)
            self.erases.append(offset)
            self.busy = 2
            if self.fault == 'erase_error':
                self.sr |= 0x10
            self.regs[address] = value & ~0x10000
            return
        super().write(cpu, access, address, size, value, user)


class CollectorWorkerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.payload, cls.metadata, cls.before, cls.target = package.build('diagnostic')
        cls.restore, cls.restore_metadata, _, _ = package.build('restore')
        vm = CollectorFlashVM(cls.payload, stop_validated=True)
        assert vm.run() == 'validated' and not vm.erases and not vm.programs
        cls.snapshot = vm.validation_snapshot

    def test_fixed_layout_boot_validation_and_distinct_new_geometry(self):
        from test_wifi_transport_patch import boot_validator
        self.assertEqual(len(self.payload), 266240)
        self.assertEqual(len(self.restore), 266240)
        self.assertEqual(self.before, BASE)
        self.assertEqual(boot_validator(self.target), 1)
        self.assertEqual(boot_validator(BASE), 1)
        self.assertEqual([x['sector'] for x in self.metadata['sectors']], [5, 23])
        self.assertEqual(self.payload[0x1000:], self.target[0x20000:0x40000] + self.target[0x1E0000:])
        self.assertEqual(self.restore[0x1000:], BASE[0x20000:0x40000] + BASE[0x1E0000:])
        with self.assertRaises(ValueError):
            package.build('arbitrary')

    def test_programs_only_sector5_and23_footer_last_then_exact_reset(self):
        vm = CollectorFlashVM(self.payload)
        self.assertEqual(vm.continue_snapshot(self.snapshot), 'reset')
        self.assertEqual(vm.erases, [0x20000, 0x1E0000])
        self.assertEqual(bytes(vm.cpu.mem_read(FLASH, 0x200000)), self.target)
        self.assertEqual(vm.flag(), 0xB6B6)
        self.assertEqual(vm.regs[0x40023C00], 0x705)

    def test_identity_protection_and_payload_guards_precede_unlock(self):
        for fault in ('identity', 'protection'):
            vm = CollectorFlashVM(self.payload, fault=fault)
            self.assertEqual(vm.run(), 'fault')
            self.assertFalse(vm.erases or vm.programs)
        for address, code in ((FLASH + 0x40000, 5), (0x20001000 + 0x100, 6)):
            vm = CollectorFlashVM(self.payload)
            old = bytes(vm.cpu.mem_read(address, 1))
            vm.cpu.mem_write(address, bytes([old[0] ^ 1]))
            self.assertEqual(vm.run(), 'fault')
            self.assertEqual(vm.phase, 0x80000000 | code)
            self.assertFalse(vm.erases or vm.programs)
            self.assertEqual(vm.key_state, 0)

    def test_erase_program_verify_and_unlock_failure_keep_reload_flag(self):
        for fault in ('unlock', 'erase_error', 'program_error', 'silent_drop'):
            vm = CollectorFlashVM(self.payload, fault=fault)
            self.assertEqual(vm.continue_snapshot(self.snapshot), 'fault')
            self.assertNotEqual(vm.flag(), 0xB6B6)
            self.assertTrue(vm.phase & 0x80000000)

    def test_retained_partial_sector5_rolls_forward(self):
        partial = bytearray(BASE)
        partial[0x20000:0x40000] = b'\xff' * 0x20000
        partial[0x20000:0x20100] = self.target[0x20000:0x20100]
        vm = CollectorFlashVM(self.payload, bytes(partial))
        self.assertEqual(vm.continue_snapshot(self.snapshot), 'reset')
        self.assertEqual(bytes(vm.cpu.mem_read(FLASH, 0x200000)), self.target)

    def test_completed_candidate_skips_both_erases(self):
        vm = CollectorFlashVM(self.payload, self.target)
        self.assertEqual(vm.continue_snapshot(self.snapshot), 'reset')
        self.assertFalse(vm.erases or vm.programs)

    def test_restore_returns_exact_baseline_without_changing_other_sectors(self):
        vm = CollectorFlashVM(self.restore, self.target)
        self.assertEqual(vm.run(), 'reset')
        self.assertEqual(vm.erases, [0x20000, 0x1E0000])
        self.assertEqual(bytes(vm.cpu.mem_read(FLASH, 0x200000)), BASE)

    def test_busy_timeout_parks_with_no_app_flag(self):
        vm = CollectorFlashVM(self.payload, fault='busy_timeout')
        self.assertEqual(vm.continue_snapshot(self.snapshot), 'fault')
        self.assertEqual(vm.phase, 0x80000009)
        self.assertFalse(vm.programs)
        self.assertNotEqual(vm.flag(), 0xB6B6)


if __name__ == '__main__':
    unittest.main(verbosity=2)
