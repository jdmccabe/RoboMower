"""Native access-table and candidate instructions; synthetic status/host reads.

No BLE, key, PIN, FOTA handler, network or complete RTOS is exercised.
"""
import struct
import unittest

import prepare_stock_wifi_service as patch
from test_collector_diagnostics import PolicyVM, BASE, FRAME, STACK, REGS
from unicorn import UC_HOOK_CODE
from unicorn import arm_const as ar


class GuardVM(PolicyVM):
    def __init__(self, image):
        self.scalars = {address: value for _, address, value in patch.SCALARS}
        self.scalars[patch.BATTERY] = 75
        self.parameters = dict(patch.PARAMETERS)
        self.read_returns = {key: 1 for key, _ in patch.PARAMETERS}
        self.host_result = 1
        self.host = self.endpoint('192.168.20.2', 50000)
        self.read_calls = []
        super().__init__(image)
        self.cpu.hook_add(UC_HOOK_CODE, self.read)

    @staticmethod
    def endpoint(host, port):
        raw = host.encode('ascii')
        assert len(raw) < 100
        return raw+b'\0'*(100-len(raw))+struct.pack('<H', port)

    def write(self, cpu, access, address, size, value, user):
        assert STACK-512 <= address and address+size <= STACK, hex(address)

    def read(self, cpu, address, size, user):
        if address not in self.scalars and address not in (patch.PARAM_READ, patch.GET_HOST):
            return
        args = [cpu.reg_read(r) for r in REGS]
        self.read_calls.append((address, args))
        if address == patch.PARAM_READ:
            module, key, width, pointer = args
            assert module == 0x258 and key in self.parameters and width == 1
            assert STACK-512 <= pointer < STACK and pointer % 4 == 0
            result = self.read_returns[key]
            if result == 1:
                cpu.mem_write(pointer, bytes([self.parameters[key]]))
        elif address == patch.GET_HOST:
            assert args[0] == 100 and args[2] == args[1]+100
            assert STACK-512 <= args[1] and args[1]+102 <= STACK
            assert len(self.host) == 102
            result = self.host_result
            if result == 1:
                cpu.mem_write(args[1], self.host)
        else:
            result = self.scalars[address]
        cpu.reg_write(ar.UC_ARM_REG_R0, result)
        cpu.reg_write(ar.UC_ARM_REG_PC, cpu.reg_read(ar.UC_ARM_REG_LR))

    def run(self, operation=patch.OPERATION, **kwargs):
        self.read_calls = []
        result = super().run(operation, **kwargs)
        self.frame_after = bytes(self.cpu.mem_read(FRAME, 16))
        return result


class StockWifiServiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.candidate = patch.build(BASE)

    def test_native_refuses_but_guarded_service_can_request(self):
        self.assertEqual(GuardVM(BASE).run(), 5)
        vm = GuardVM(self.candidate)
        self.assertEqual(vm.run(), 0)
        self.assertEqual([a for a, _ in vm.read_calls],
                         [patch.PARAM_READ]*4+[a for _, a, _ in patch.SCALARS]+[patch.BATTERY, patch.GET_HOST])
        self.assertEqual(vm.frame_after[4:12], struct.pack('<4H', *patch.OPERATION, 0, 0))

    def test_failed_or_noncanonical_parameter_read_never_uses_fallback(self):
        for key, expected in patch.PARAMETERS:
            for bad_result in (0, 2, 0xffffffff):
                vm = GuardVM(self.candidate)
                vm.read_returns[key] = bad_result
                self.assertEqual(vm.run(), 5, (key, bad_result))
            for value in (1-expected, 2, 255):
                vm = GuardVM(self.candidate)
                vm.parameters[key] = value
                self.assertEqual(vm.run(), 5, (key, value))

    def test_every_stopped_idle_power_and_error_gate_is_required(self):
        for name, address, expected in patch.SCALARS:
            for value in (expected ^ 1, 255):
                vm = GuardVM(self.candidate)
                vm.scalars[address] = value
                self.assertEqual(vm.run(), 5, (name, value))
        for battery in (0, 24, 101, 0xffffffff):
            vm = GuardVM(self.candidate)
            vm.scalars[patch.BATTERY] = battery
            self.assertEqual(vm.run(), 5, battery)
        for battery in (25, 100):
            vm = GuardVM(self.candidate)
            vm.scalars[patch.BATTERY] = battery
            self.assertEqual(vm.run(), 0, battery)

    def test_only_canonical_private_lan_and_high_port_are_admitted(self):
        accepted = ('10.0.0.1', '172.16.0.1', '172.31.255.254', '192.168.1.2')
        for host in accepted:
            for port in (1024, 65535):
                vm = GuardVM(self.candidate)
                vm.host = vm.endpoint(host, port)
                self.assertEqual(vm.run(), 0, (host, port))
        rejected = ('fota.husqvarna.net', '', '127.0.0.1', '169.254.1.1', '8.8.8.8',
                    '172.15.0.1', '172.32.0.1', '192.169.1.2', '010.0.0.1',
                    '10.00.0.1', '10.0.0.256', '10.0.0', '10.0.0.1.2',
                    ' 10.0.0.1', '10.0.0.1 ', '10..0.1', '10.0.0.-1',
                    '10.0.0.000', '10.0.0.1:50000', '10.0.0.1\n')
        for host in rejected:
            vm = GuardVM(self.candidate)
            vm.host = vm.endpoint(host, 50000)
            self.assertEqual(vm.run(), 5, host)
        for port in (0, 1, 443, 1023):
            vm = GuardVM(self.candidate)
            vm.host = vm.endpoint(accepted[0], port)
            self.assertEqual(vm.run(), 5, port)

    def test_host_read_failure_hidden_padding_and_missing_nul_are_denied(self):
        for result in (0, 2):
            vm = GuardVM(self.candidate)
            vm.host_result = result
            self.assertEqual(vm.run(), 5)
        for host in (b'1'*100, b'10.0.0.1\0hidden'.ljust(100, b'\0')):
            vm = GuardVM(self.candidate)
            vm.host = host+struct.pack('<H', 50000)
            self.assertEqual(vm.run(), 5)

    def test_malformed_request_and_other_roles_gain_no_extra_permission(self):
        base, candidate = GuardVM(BASE), GuardVM(self.candidate)
        for length in (1, 4, 65535):
            self.assertEqual(candidate.run(declared=length), 5)
            self.assertFalse(candidate.read_calls)
        for level in (0, 1, 3, 4, 5):
            self.assertEqual(candidate.run(level=level), base.run(level=level))
            self.assertFalse(candidate.read_calls)

    def test_existing_native_grants_and_fallback_are_untouched(self):
        base, candidate = GuardVM(BASE), GuardVM(self.candidate)
        for fallback in (0, 0x3f):
            for security in (False, True):
                for level in range(6):
                    before = base.run(level=level, fallback=fallback, security=security)
                    after = candidate.run(level=level, fallback=fallback, security=security)
                    if before == 5 and level == 2:
                        # An explicit native denial takes precedence over its
                        # fallback mask. This remains the one intended override.
                        self.assertEqual(after, 0, (fallback, security, level))
                        self.assertEqual(len(candidate.read_calls), 13)
                    else:
                        self.assertEqual(after, before, (fallback, security, level))
                        self.assertFalse(candidate.read_calls)

    def test_entire_native_access_table_keeps_all_other_decisions(self):
        base, candidate = GuardVM(BASE), GuardVM(self.candidate)
        offset = patch.original.ACCESS_TABLE-patch.FLASH
        for n in range(patch.original.ACCESS_COUNT):
            major, minor, _ = struct.unpack_from('<HHI', BASE, offset+8*n)
            for level in range(6):
                if (major, minor) == patch.OPERATION and level == 2:
                    continue
                self.assertEqual(candidate.run((major, minor), level=level),
                                 base.run((major, minor), level=level), (major, minor, level))
                self.assertFalse(candidate.read_calls)

    def test_footer_fixed_sectors_and_original_fota_handler_preserved(self):
        patch.original.check_footer(self.candidate)
        changed = {i for i, (a, b) in enumerate(zip(BASE, self.candidate)) if a != b}
        self.assertTrue(changed)
        self.assertTrue(all(0x20000 <= i < 0x40000 or 0x1e0000 <= i < 0x200000 for i in changed))
        for low, high in ((0x08020db8, 0x08020df4), (0x08103fa8, 0x08103fda), (0x08180de0, 0x08180e46)):
            self.assertEqual(self.candidate[low-patch.FLASH:high-patch.FLASH], BASE[low-patch.FLASH:high-patch.FLASH])
        with self.assertRaises(ValueError):
            patch.build(bytes(len(BASE)))


if __name__ == '__main__':
    unittest.main(verbosity=2)
