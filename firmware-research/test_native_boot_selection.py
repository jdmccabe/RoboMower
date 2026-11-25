"""Offline boot-selector tests, with hardware init and app gates mocked.

The unchanged selector, SRAM flag helpers and staged loader execute. This is
not a full reset simulation or proof of physical power-loss recovery.
"""
import struct
import unittest

from test_native_staged_loader import NativeBoot, inert_payload, staged, RAM_STACK, STACK, RETURN
from unicorn.arm_const import UC_ARM_REG_SP, UC_ARM_REG_LR


class BootSelection(NativeBoot):
    def __init__(self, data, flag=0, application_valid=True):
        self.application_valid = application_valid
        self.selected, self.calls, self.reset_flag = None, [], None
        super().__init__(data)
        self.cpu.mem_write(0x20000000, struct.pack('<H', flag))

    def hook(self, cpu, address, size, user):
        if address in (0x0801D154, 0x0801CD32, 0x0801CFD8):
            self.selected = {0x0801D154: 'application', 0x0801CD32: 'boot-services',
                             0x0801CFD8: 'reset'}[address]
            self.reset_flag = int.from_bytes(self.cpu.mem_read(0x20000000, 2), 'little')
            self.cpu.emu_stop()
        elif address in (0x0801CDD4, 0x0801D1AC, 0x080019C8):
            self.calls.append(address)
            self.finish(1)  # Peripheral initialization/event dispatch only.
        elif address == 0x08006E9A:
            self.calls.append(address)
            self.finish(int(self.application_valid))  # Application checksum gate.
        elif address == 0x080001B4:
            self.calls.append(address)
            self.finish(1)  # Existing application-start retry-count policy.
        elif (0x0801CCBC <= address < 0x0801CD32
              or 0x0801D17A <= address < 0x0801D1AC):
            pass  # Execute native branch selection and SRAM flag reads/writes.
        else:
            super().hook(cpu, address, size, user)

    def select(self):
        self.cpu.reg_write(UC_ARM_REG_SP, STACK)
        self.cpu.reg_write(UC_ARM_REG_LR, RETURN | 1)
        self.cpu.emu_start(0x0801CCBD, RETURN + 2, count=5_000_000)
        assert self.selected or self.entered, 'Selector exceeded instruction bound'
        return 'ram-installer' if self.entered else self.selected


class BootSelectionTests(unittest.TestCase):
    def test_zero_flag_loads_staged_worker_before_app_validity(self):
        native = BootSelection(staged(inert_payload()), application_valid=False)
        self.assertEqual(native.select(), 'ram-installer')
        self.assertNotIn(0x08006E9A, native.calls)

    def test_unrecognized_flag_clears_then_loads_worker(self):
        for flag in (0xFFFF, 0x1234, RAM_STACK & 0xFFFF):
            with self.subTest(flag=flag):
                native = BootSelection(staged(inert_payload()), flag=flag, application_valid=False)
                self.assertEqual(native.select(), 'ram-installer')
                self.assertEqual(native.entered['msp'], RAM_STACK)

    def test_application_flag_bypasses_valid_staging_when_app_valid(self):
        native = BootSelection(staged(inert_payload()), flag=0xB6B6)
        self.assertEqual(native.select(), 'application')
        self.assertEqual(native.reads, [])

    def test_application_flag_with_invalid_app_does_not_load_staged_worker(self):
        native = BootSelection(staged(inert_payload()), flag=0xB6B6, application_valid=False)
        self.assertEqual(native.select(), 'boot-services')
        self.assertEqual(native.reads, [])

    def test_service_flag_bypasses_both_staging_and_app(self):
        native = BootSelection(staged(inert_payload()), flag=0xA5A5)
        self.assertEqual(native.select(), 'boot-services')
        self.assertEqual(native.reads, [])
        self.assertNotIn(0x08006E9A, native.calls)

    def test_invalid_staged_header_sets_app_flag_then_requests_reset(self):
        data = bytearray(staged(inert_payload()))
        data[20] ^= 1
        native = BootSelection(bytes(data))
        self.assertEqual(native.select(), 'reset')
        self.assertEqual(native.reset_flag, 0xB6B6)
        self.assertEqual(native.reads, [(0, 24)])
        next_reset = BootSelection(bytes(data), flag=native.reset_flag)
        self.assertEqual(next_reset.select(), 'application')

    def test_repeated_worker_entry_from_its_vector_stack_flag(self):
        first = BootSelection(staged(inert_payload()), application_valid=False)
        self.assertEqual(first.select(), 'ram-installer')
        retained_flag = int.from_bytes(first.cpu.mem_read(0x20000000, 2), 'little')
        self.assertEqual(retained_flag, RAM_STACK & 0xFFFF)
        # A second modeled selector call, not a physical reset or SRAM guarantee.
        second = BootSelection(staged(inert_payload()), flag=retained_flag, application_valid=False)
        self.assertEqual(second.select(), 'ram-installer')


if __name__ == '__main__':
    unittest.main(verbosity=2)
