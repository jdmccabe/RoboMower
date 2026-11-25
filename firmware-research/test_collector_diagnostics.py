"""Execute exact native access policy in an isolated Cortex-M fixture.

The per-link login getter is a fixture, not a test of RSA login or BLE. The
native access table, fallback path and candidate instructions execute unchanged.
No collector acquisition, network or hardware environment is emulated.
"""
import struct
import unittest

import prepare_collector_diagnostics as patch
from unicorn import (Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS,
                     UC_HOOK_CODE, UC_HOOK_MEM_WRITE, UC_PROT_READ, UC_PROT_EXEC)
from unicorn import arm_const as ar

FRAME, INPUT, STACK, RETURN = 0x20001000, 0x20002000, 0x2004F000, 0x081FF100
LINK = 0x1234567
SAVED = tuple(getattr(ar, 'UC_ARM_REG_R' + str(n)) for n in range(4, 12))
REGS = (ar.UC_ARM_REG_R0, ar.UC_ARM_REG_R1, ar.UC_ARM_REG_R2, ar.UC_ARM_REG_R3)
BASE = patch.BASELINE.read_bytes()


class PolicyVM:
    def __init__(self, image):
        c = self.cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
        c.ctl_set_cpu_model(ar.UC_CPU_ARM_CORTEX_M4)
        c.mem_map(patch.FLASH, 0x200000, UC_PROT_READ | UC_PROT_EXEC)
        c.mem_write(patch.FLASH, image)
        c.mem_map(0x20000000, 0x50000)
        # Literal used by the actual policy, not a guessed authentication state.
        self.state = struct.unpack_from('<I', image, 0x08032BC0 - patch.FLASH)[0]
        assert self.state == 0x200395D4
        c.hook_add(UC_HOOK_CODE, self.login, begin=patch.GET_LOGIN, end=patch.GET_LOGIN)
        c.hook_add(UC_HOOK_CODE, self.finish, begin=RETURN, end=RETURN)
        c.hook_add(UC_HOOK_MEM_WRITE, self.write)

    def login(self, cpu, address, size, user):
        assert cpu.reg_read(ar.UC_ARM_REG_R0) == LINK
        self.login_calls += 1
        cpu.reg_write(ar.UC_ARM_REG_R0, self.level)
        cpu.reg_write(ar.UC_ARM_REG_PC, cpu.reg_read(ar.UC_ARM_REG_LR))

    def finish(self, cpu, address, size, user):
        self.returned = True
        cpu.emu_stop()

    def write(self, cpu, access, address, size, value, user):
        assert STACK - 256 <= address and address + size <= STACK, hex(address)

    def run(self, operation, *, level=2, payload=b'', declared=None,
            input_pointer=INPUT, fallback=0, security=True):
        c = self.cpu
        self.level, self.returned, self.login_calls = level, False, 0
        c.mem_write(FRAME, struct.pack('<IHHHHI', LINK, *operation, 0,
                                    len(payload) if declared is None else declared, input_pointer))
        c.mem_write(INPUT, payload or bytes(4))
        c.mem_write(self.state, struct.pack('<I', fallback))
        c.mem_write(self.state + 0x14, bytes([int(security)]))
        for r, v in zip(REGS, (FRAME, 0x2345678, 0x3456789, 0x456789A)):
            c.reg_write(r, v)
        for n, r in enumerate(SAVED):
            c.reg_write(r, 0x44000000 + n)
        c.reg_write(ar.UC_ARM_REG_SP, STACK)
        c.reg_write(ar.UC_ARM_REG_LR, RETURN | 1)
        # The instruction ceiling bounds each case. A per-call timer creates
        # thousands of Windows timer threads during the native-table sweep.
        c.emu_start(patch.HOOK | 1, RETURN + 2, count=30000)
        assert self.returned and c.reg_read(ar.UC_ARM_REG_SP) == STACK
        assert [c.reg_read(r) for r in SAVED] == [0x44000000 + n for n in range(8)]
        return c.reg_read(ar.UC_ARM_REG_R0)


class CollectorAccessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.candidate = patch.build(BASE)

    def test_existing_native_policy_reproduces_public_and_service_refusal(self):
        vm = PolicyVM(BASE)
        for level in (0, 1, 2, 4, 5):
            self.assertEqual(vm.run((5412, 0), level=level), 5)
        self.assertEqual(vm.run((5412, 0), level=3), 0)

    def test_authenticated_status_getters_are_admitted_without_advanced_login(self):
        vm = PolicyVM(self.candidate)
        for op in patch.GLOBAL_GETTERS:
            self.assertEqual(vm.run(op), 0, op)
        for op in patch.CHANNEL_GETTERS:
            for channel in (8, 9):
                self.assertEqual(vm.run(op, payload=struct.pack('<I', channel)), 0, (op, channel))

    def test_public_operator_and_other_levels_gain_no_permission(self):
        vm = PolicyVM(self.candidate)
        for level in (0, 1, 4, 5):
            for op in patch.GLOBAL_GETTERS:
                self.assertEqual(vm.run(op, level=level), 5)
            for op in patch.CHANNEL_GETTERS:
                self.assertEqual(vm.run(op, level=level, payload=struct.pack('<I', 8)), 5)

    def test_service_cannot_inspect_vendor_channels_or_invalid_indices(self):
        vm = PolicyVM(self.candidate)
        for op in patch.CHANNEL_GETTERS:
            for channel in (*range(8), 10, 0xFFFFFFFF):
                self.assertEqual(vm.run(op, payload=struct.pack('<I', channel)), 5)

    def test_malformed_lengths_and_null_channel_input_remain_denied(self):
        vm = PolicyVM(self.candidate)
        for op in patch.GLOBAL_GETTERS:
            for length in (1, 4, 65535):
                self.assertEqual(vm.run(op, payload=bytes(4), declared=length), 5)
        for op in patch.CHANNEL_GETTERS:
            for length in (0, 1, 3, 5, 65535):
                self.assertEqual(vm.run(op, payload=struct.pack('<I', 8), declared=length), 5)
            self.assertEqual(vm.run(op, payload=struct.pack('<I', 8), input_pointer=0), 5)

    def test_every_other_collector_command_preserves_original_policy(self):
        original, candidate = PolicyVM(BASE), PolicyVM(self.candidate)
        for major, end in ((5412, 22), (5612, 12), (7108, 12)):
            for minor in range(end):
                op = (major, minor)
                if op in patch.GLOBAL_GETTERS or op in patch.CHANNEL_GETTERS:
                    continue
                for level in range(6):
                    self.assertEqual(candidate.run(op, level=level, payload=struct.pack('<I', 8)),
                                     original.run(op, level=level, payload=struct.pack('<I', 8)))

    def test_all_explicit_native_table_records_keep_original_permissions(self):
        original, candidate = PolicyVM(BASE), PolicyVM(self.candidate)
        offset = patch.ACCESS_TABLE - patch.FLASH
        for n in range(patch.ACCESS_COUNT):
            major, minor, mask = struct.unpack_from('<HHI', BASE, offset + 8*n)
            op = (major, minor)
            for level in range(6):
                with self.subTest(operation=op, level=level):
                    self.assertEqual(candidate.run(op, level=level), original.run(op, level=level))

    def test_existing_advanced_and_fallback_decisions_are_retained(self):
        original, candidate = PolicyVM(BASE), PolicyVM(self.candidate)
        for op in ((5412, 0), (5412, 8), (5612, 8), (65534, 1), (4664, 4)):
            for level in range(6):
                for fallback in (0, 0x3F):
                    for security in (False, True):
                        if level == 2 and op == (5412, 0) and not fallback and security:
                            continue
                        self.assertEqual(candidate.run(op, level=level, fallback=fallback, security=security),
                                         original.run(op, level=level, fallback=fallback, security=security))

    def test_candidate_keeps_boot_footer_and_exact_scope(self):
        patch.check_footer(self.candidate)
        differences = {n for n, (a, b) in enumerate(zip(BASE, self.candidate)) if a != b}
        self.assertTrue(differences)
        self.assertTrue(all(0x20000 <= n < 0x40000 or 0x1E0000 <= n < 0x200000 for n in differences))
        with self.assertRaises(ValueError):
            patch.build(bytes(0x200000))


if __name__ == '__main__':
    unittest.main(verbosity=2)
