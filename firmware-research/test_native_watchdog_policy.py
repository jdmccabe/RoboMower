"""Execute original boot reset policy; mock only watchdog/clock/reset endpoints."""
import struct
import unittest
from test_native_staged_loader import NativeBoot, STACK, RETURN
from unicorn.arm_const import UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_R1


class PolicyVM(NativeBoot):
    def __init__(self, flags):
        self.calls = []
        self.outcome = None
        super().__init__(b'')
        self.cpu.mem_map(0x40023000, 0x1000)
        self.cpu.mem_map(0xE0042000, 0x1000)
        self.cpu.mem_write(0x40023874, struct.pack('<I', flags))
        self.cpu.mem_write(0xE0042008, struct.pack('<I', 0x1000))

    def hook(self, cpu, address, size, user):
        if address in (0x080075A6, 0x080075E2, 0x08007440, RETURN):
            self.outcome = {0x080075A6: 'iwdg-test-loop', 0x080075E2: 'wwdg-test-loop',
                            0x08007440: 'software-reset', RETURN: 'return'}[address]
            cpu.emu_stop()
        elif address in (0x0800762C, 0x08007634, 0x0800763C, 0x08007644,
                         0x0800764E, 0x08002614, 0x080024E4, 0x080036D0,
                         0x080036E4, 0x0800371E):
            self.calls.append((address, cpu.reg_read(UC_ARM_REG_R0), cpu.reg_read(UC_ARM_REG_R1)))
            self.finish(0)
        elif not 0x08007564 <= address <= 0x080075FC:
            raise AssertionError('Unexpected policy instruction: ' + hex(address))

    def run(self):
        self.cpu.reg_write(UC_ARM_REG_SP, STACK)
        self.cpu.reg_write(UC_ARM_REG_LR, RETURN | 1)
        self.cpu.emu_start(0x08007565, RETURN + 2, count=1000)
        assert self.outcome
        return self.outcome


class WatchdogPolicyTests(unittest.TestCase):
    def test_software_reset_runs_iwdg_test_and_clears_old_flags(self):
        vm = PolicyVM(0x14000000)
        self.assertEqual(vm.run(), 'iwdg-test-loop')
        self.assertEqual([x[0] for x in vm.calls],
                         [0x0800762C, 0x08007634, 0x0800763C, 0x08007644, 0x0800764E, 0x08002614])
        self.assertEqual([x[1] for x in vm.calls[:3]], [0x5555, 0, 1])

    def test_iwdg_reset_runs_wwdg_test_without_clearing_iwdg_flag(self):
        vm = PolicyVM(0x24000000)
        self.assertEqual(vm.run(), 'wwdg-test-loop')
        self.assertEqual([x[0] for x in vm.calls], [0x080024E4, 0x080036D0, 0x080036E4, 0x0800371E])

    def test_both_watchdog_flags_clear_and_continue_startup(self):
        vm = PolicyVM(0x64000000)
        self.assertEqual(vm.run(), 'return')
        self.assertEqual([x[0] for x in vm.calls], [0x08002614])


if __name__ == '__main__':
    unittest.main(verbosity=2)
