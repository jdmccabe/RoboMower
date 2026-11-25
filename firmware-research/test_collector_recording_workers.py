"""Execute the exact sparse installer pair in the existing flash model."""
import unittest

import prepare_collector_recording_workers as workers
from test_ram_flash_worker import FlashVM, FLASH
from test_wifi_transport_patch import boot_validator


OFFSETS = (0x20000, 0x60000, 0x1E0000)
ERASE = dict(zip((0x1012A, 0x1013A, 0x101DA), OFFSETS))


class RecordingFlashVM(FlashVM):
    def write(self, cpu, access, address, size, value, user):
        if FLASH <= address < FLASH + 0x200000:
            assert size == 2 and address % 2 == 0 and self.busy == 0
            assert any(FLASH + off <= address < FLASH + off + 0x20000 for off in OFFSETS)
            assert self.regs[0x40023C10] == 0x101 and not self.regs[0x40023C00] & 0x600
            previous = bytes(cpu.mem_read(address, 2))
            programmed = (int.from_bytes(previous, 'little') & value).to_bytes(2, 'little')
            if self.fault == 'silent_drop' and address >= FLASH + 0x1E0000:
                programmed = previous
            self.pending = address, programmed
            self.programs.append(address)
            self.busy = 2
            return
        if address == 0x40023C10 and value & 0x10000:
            assert size == 4 and self.busy == 0
            assert not self.regs[address] & 0x80000000 and not self.regs[0x40023C00] & 0x600
            assert value in ERASE and not value & (4 | 0x8000)
            offset = ERASE[value]
            cpu.mem_write(FLASH + offset, b'\xff' * 0x20000)
            self.erases.append(offset)
            self.busy = 2
            self.regs[address] = value & ~0x10000
            return
        super().write(cpu, access, address, size, value, user)


class RecordingWorkerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        p = workers.patch
        cls.baseline = p.original.BASELINE.read_bytes()
        cls.target = p.build(cls.baseline, p.recovery.prior_records())
        cls.install, _, _, _ = workers.package(cls.baseline, cls.target, 'diagnostic')
        cls.restore, _, _, _ = workers.package(cls.baseline, cls.target, 'restore')
        vm = RecordingFlashVM(cls.install, cls.baseline, stop_validated=True)
        assert vm.run() == 'validated' and not vm.erases and not vm.programs
        cls.snapshot = vm.validation_snapshot

    def test_sparse_data_layout_and_boot_check(self):
        self.assertEqual(len(self.install), 0x43100)
        self.assertEqual(len(self.restore), 0x43100)
        self.assertEqual(boot_validator(self.target), 1)
        self.assertEqual(boot_validator(self.baseline), 1)
        bad = bytearray(self.target)
        bad[0x1E0020] = 0
        with self.assertRaisesRegex(ValueError, 'Omitted terminal'):
            workers.compact_body(bad)

    def test_install_and_restore_exactly_three_sectors_with_footer_last(self):
        for payload, before, after in ((self.install, self.baseline, self.target),
                                       (self.restore, self.target, self.baseline)):
            vm = RecordingFlashVM(payload, before)
            self.assertEqual(vm.run(), 'reset')
            self.assertEqual(vm.erases, list(OFFSETS))
            self.assertGreaterEqual(vm.programs[-1], FLASH + 0x1FFF00)
            self.assertEqual(bytes(vm.cpu.mem_read(FLASH, 0x200000)), after)

    def test_partial_terminal_sector_repairs_without_rewriting_exact_sectors(self):
        partial = bytearray(self.target)
        partial[0x1E0000:0x200000] = b'\xff' * 0x20000
        partial[0x1E0020] = 0
        vm = RecordingFlashVM(self.install, bytes(partial))
        self.assertEqual(vm.continue_snapshot(self.snapshot), 'reset')
        self.assertEqual(vm.erases, [0x1E0000])
        self.assertEqual(bytes(vm.cpu.mem_read(FLASH, 0x200000)), self.target)

    def test_rejects_tampered_sparse_bytes_before_unlock(self):
        vm = RecordingFlashVM(self.install, self.baseline)
        vm.cpu.mem_write(0x20043100 - 4, b'\0' * 4)
        self.assertEqual(vm.run(), 'fault')
        self.assertEqual(vm.phase, 0x80000006)
        self.assertEqual(vm.erases, [])
        self.assertEqual(vm.key_state, 0)

    def test_rejects_outside_image_in_middle_gap_before_unlock(self):
        vm = RecordingFlashVM(self.install, self.baseline)
        addr = FLASH + 0x40000
        vm.cpu.mem_write(addr, bytes([self.baseline[addr - FLASH] ^ 1]))
        self.assertEqual(vm.run(), 'fault')
        self.assertEqual(vm.phase, 0x80000005)
        self.assertEqual(vm.erases, [])
        self.assertEqual(vm.key_state, 0)

    def test_terminal_readback_mismatch_never_selects_main(self):
        vm = RecordingFlashVM(self.install, self.baseline, fault='silent_drop')
        self.assertEqual(vm.continue_snapshot(self.snapshot), 'fault')
        self.assertEqual(vm.phase, 0x8000000A)
        self.assertNotEqual(vm.flag(), 0xB6B6)


if __name__ == '__main__':
    unittest.main(verbosity=2)
