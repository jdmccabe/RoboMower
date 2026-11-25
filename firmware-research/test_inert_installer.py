"""Offline native loader plus actual inert worker; no hardware access."""
import struct
import unittest

from prepare_inert_installer import build, RAM, PARK, EXIT, MARKER, RELEASE, VALUE
from test_native_staged_loader import NativeBoot, staged, RAM_ENTRY
from test_native_boot_selection import BootSelection
from unicorn import UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_SP, UC_ARM_REG_R3


class InertVM(NativeBoot):
    def __init__(self, payload):
        super().__init__(staged(payload))
        self.parked, self.stop_at_park, self.reset_request = False, True, None
        self.cpu.mem_map(0xE000E000, 0x1000)
        self.cpu.hook_add(UC_HOOK_MEM_WRITE, self.reset_write, begin=0xE000ED0C, end=0xE000ED0F)

    def reset_write(self, cpu, access, address, size, value, user):
        assert address == 0xE000ED0C and size == 4
        self.reset_request = value
        cpu.emu_stop()

    def hook(self, cpu, address, size, user):
        if address == RAM_ENTRY:
            self.entered = {'entry': address, 'msp': cpu.reg_read(UC_ARM_REG_SP)}
        elif address == PARK and self.stop_at_park:
            self.parked = True
            cpu.emu_stop()
        elif RAM + 8 <= address < MARKER:
            pass
        else:
            super().hook(cpu, address, size, user)

    def leave(self, release):
        self.stop_at_park = False
        if release:
            self.cpu.mem_write(RELEASE, struct.pack('<I', 1))
        else:
            self.cpu.reg_write(UC_ARM_REG_R3, 1)
        self.cpu.emu_start(PARK | 1, MARKER, count=100)
        assert self.reset_request is not None


class InertInstallerTests(unittest.TestCase):
    def test_native_loader_copies_full_payload_then_worker_marks_and_parks(self):
        payload, metadata = build()
        vm = InertVM(payload)
        vm.run()
        self.assertTrue(vm.parked)
        self.assertEqual(int.from_bytes(vm.cpu.mem_read(MARKER, 4), 'little'), VALUE)
        self.assertEqual(int.from_bytes(vm.cpu.mem_read(RELEASE, 4), 'little'), 0)
        expected = bytearray(payload)
        struct.pack_into('<H', expected, 0, 0xB6B6)
        struct.pack_into('<I', expected, MARKER - RAM, VALUE)
        self.assertEqual(vm.cpu.mem_read(RAM, len(payload)), expected)
        self.assertEqual(vm.cpu.mem_read(0xC0000000, len(payload)), payload)

    def test_host_release_requests_reset_and_native_selector_then_chooses_app(self):
        payload, metadata = build()
        vm = InertVM(payload); vm.run(); vm.leave(True)
        self.assertEqual(vm.reset_request, 0x05FA0004)
        flag = int.from_bytes(vm.cpu.mem_read(RAM, 2), 'little')
        next_boot = BootSelection(staged(payload), flag=flag)
        self.assertEqual(next_boot.select(), 'application')

    def test_counter_expiry_has_same_normal_reset_exit(self):
        payload, metadata = build()
        vm = InertVM(payload); vm.run(); vm.leave(False)
        self.assertEqual(vm.reset_request, 0x05FA0004)


if __name__ == '__main__':
    unittest.main(verbosity=2)
