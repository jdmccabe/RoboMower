"""Native copy/getter execution and fixed read-only wire scope; no mower I/O."""
import struct
import unittest
from unittest.mock import patch

import read_native_logging as host
from ble_status import frame
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS, UC_HOOK_MEM_WRITE, UC_PROT_READ, UC_PROT_EXEC
from unicorn import arm_const as arm


class Logging(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.image = host.audit()

    def native(self, entry, output=0x20001000, level=3):
        cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
        cpu.ctl_set_cpu_model(arm.UC_CPU_ARM_CORTEX_M4)
        cpu.mem_map(0x08000000, 0x200000, UC_PROT_READ | UC_PROT_EXEC)
        cpu.mem_write(0x08000000, self.image)
        cpu.mem_map(0x20000000, 0x50000)
        # These actual native literals point into external RAM, not SRAM.
        cpu.mem_map(0xC06AE000, 0x6000)
        expected = struct.pack('<10I', *range(101, 111))
        cpu.mem_write(host.COUNTERS_RAM, expected)
        cpu.mem_write(host.LEVEL_RAM, bytes([level]))
        cpu.mem_write(0x20000FF0, b'\xa5'*72)
        cpu.reg_write(arm.UC_ARM_REG_R0, output)
        cpu.reg_write(arm.UC_ARM_REG_SP, 0x2004F000)
        cpu.reg_write(arm.UC_ARM_REG_LR, 0x081FF101)

        def write(_cpu, _access, address, size, _value, _data):
            self.assertTrue(0x20001000 <= address and address+size <= 0x20001028
                            or 0x2004EFE0 <= address and address+size <= 0x2004F000, hex(address))

        cpu.hook_add(UC_HOOK_MEM_WRITE, write)
        # Stop at the return address; do not execute its erased flash bytes.
        cpu.emu_start(entry | 1, 0x081FF100, count=10000)
        self.assertEqual(cpu.reg_read(arm.UC_ARM_REG_PC), 0x081FF100)
        self.assertEqual(cpu.reg_read(arm.UC_ARM_REG_SP), 0x2004F000)
        self.assertEqual(bytes(cpu.mem_read(host.COUNTERS_RAM, 40)), expected)
        self.assertEqual(bytes(cpu.mem_read(0x20000FF0, 16)), b'\xa5'*16)
        self.assertEqual(bytes(cpu.mem_read(0x20001028, 16)), b'\xa5'*16)
        return cpu, expected

    def test_actual_getter_and_native_memcpy_copy_ten_counters_without_clearing_them(self):
        cpu, expected = self.native(host.COUNTERS_BODY)
        self.assertEqual(bytes(cpu.mem_read(0x20001000, 40)), expected)
        self.native(host.COUNTERS_BODY, output=0)  # Native null-output branch is also non-destructive.

    def test_actual_log_level_getter_returns_each_level_without_writes(self):
        for level in range(4):
            cpu, _ = self.native(host.LEVEL_BODY, level=level)
            self.assertEqual(cpu.reg_read(arm.UC_ARM_REG_R0), level)

    def test_wire_scope_blocks_control_auth_and_repeated_logging_getters(self):
        session = host.LoggingSession(None)
        for op in ((4550, 0), (4550, 1), (4550, 4), (4550, 5), (4664, 10), (4842, 1), (4562, 0)):
            with self.subTest(op=op), self.assertRaisesRegex(RuntimeError, 'getter allowlist'):
                session.prepare_request(frame(1, b'\0\xaf'+struct.pack('<HHH', *op, 0)))
        packet = frame(1, b'\0\xaf'+struct.pack('<HHH', *host.COUNTERS, 0))
        session.prepare_request(packet)
        with self.assertRaisesRegex(RuntimeError, 'only once'):
            session.prepare_request(packet)

    def test_malformed_counter_or_level_data_is_not_accepted(self):
        for op, body in ((host.LEVEL, b''), (host.LEVEL, b'\4'), (host.COUNTERS, bytes(39)),
                         (host.COUNTERS, bytes(41)), ((4550, 4), bytes(40))):
            with self.subTest(op=op, count=len(body)), self.assertRaises(RuntimeError):
                host.decode(op, body)

    def test_default_never_touches_hardware(self):
        with patch.object(host, 'BleakClient', side_effect=AssertionError('Native I/O')):
            self.assertEqual(host.main([]), 0)


if __name__ == '__main__':
    unittest.main(verbosity=2)
