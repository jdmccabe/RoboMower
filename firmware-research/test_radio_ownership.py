"""Check the read-only ownership diagnostic and both exact flash workers."""
import json
import struct
import unittest

import prepare_radio_ownership as patch
import test_collector_read_workers as flash
from onboard_logger import inspect_bindings as native
from test_collector_diagnostics import BASE, FRAME, INPUT, LINK, REGS, PolicyVM, SAVED
from unicorn import arm_const as arm


class OwnershipVM(native.NativeFixture):
    def __init__(self, image):
        super().__init__(image)
        for address, width in ((0x40004000, 0x1000), (0x40020000, 0x3000),
                               (0x40026000, 0x1000), (0xE000E000, 0x1000)):
            self.cpu.mem_map(address, width)
        self.entry = struct.unpack_from('<I', image, patch.DISPATCH + 4 - native.BASE)[0] & ~1
        self.cpu.hook_add(native.UC_HOOK_CODE, self.boundary)
        self.stack_low = native.STACK

    def boundary(self, cpu, address, size, data):
        if address == patch.original.GET_LOGIN:
            assert cpu.reg_read(arm.UC_ARM_REG_R0) == LINK
            cpu.reg_write(arm.UC_ARM_REG_R0, self.level)
        elif address == patch.LEGACY:
            assert (cpu.reg_read(arm.UC_ARM_REG_R0), cpu.reg_read(arm.UC_ARM_REG_R1)) == (FRAME, native.CALLBACK | 1)
            self.legacy_calls += 1
        else:
            return
        cpu.reg_write(arm.UC_ARM_REG_PC, cpu.reg_read(arm.UC_ARM_REG_LR))

    def hook(self, cpu, address, size, data):
        if address != native.CALLBACK:
            return super().hook(cpu, address, size, data)
        frame, result, length, pointer = (cpu.reg_read(register) for register in REGS)
        assert frame == FRAME and (result, length) in ((0, patch.REPLY.size), (1, 0))
        self.reply = result, bytes(cpu.mem_read(pointer, length)) if length else b''
        cpu.reg_write(arm.UC_ARM_REG_PC, cpu.reg_read(arm.UC_ARM_REG_LR))

    def write(self, cpu, access, address, size, value, data):
        assert native.STACK - 256 <= address and address + size <= native.STACK, hex(address)
        self.stack_low = min(address, self.stack_low)

    def request(self, *, level=2, argument=patch.ARGUMENT, declared=4, pointer=INPUT,
                ready=True, radio=True, uart=True, queues=(0x2000E000,) * 4):
        self.level, self.done, self.reply, self.legacy_calls = level, False, None, 0
        c = self.cpu
        c.mem_write(FRAME, struct.pack('<IHHHHI', LINK, *patch.OPERATION, 0, declared, pointer))
        c.mem_write(INPUT, argument)
        c.mem_write(0x20039930, bytes(1200))
        c.mem_write(0x200420AC, struct.pack('<I', queues[3]))
        for index, (callback, queue) in enumerate(zip(patch.CALLBACKS[:3], queues[:3])):
            descriptor = 0x20003000 + index * 32
            c.mem_write(descriptor + 4, struct.pack('<I', queue))
            c.mem_write(0x20039930 + index * 12, struct.pack('<IIB3x', descriptor, callback, 1))
        values = tuple(0x6000 + n for n in range(len(patch.READ_ADDRESSES)))
        for address, value in zip(patch.READ_ADDRESSES, values):
            c.mem_write(address, struct.pack('<I', value))
        c.mem_write(0x200420BE, bytes([int(ready)]))
        c.mem_write(0x20045CE1, bytes([int(radio), int(radio)]))
        c.mem_write(0x2001DEB0, bytes([int(uart)]))
        before = {address: bytes(c.mem_read(address, 4)) for address in patch.READ_ADDRESSES}
        for index, register in enumerate(SAVED):
            c.reg_write(register, 0x44000000 + index)
        self.call(self.entry, FRAME, native.CALLBACK | 1)
        assert [c.reg_read(register) for register in SAVED] == [0x44000000 + index for index in range(8)]
        assert all(bytes(c.mem_read(address, 4)) == raw for address, raw in before.items())
        if self.reply and self.reply[0] == 0:
            actual = patch.REPLY.unpack(self.reply[1])
            assert actual[:6] == (patch.MAGIC, 1, *queues)
            assert actual[6:] == tuple(struct.unpack('<I', before[address])[0] for address in patch.READ_ADDRESSES)
        return self.reply


class OwnershipPolicyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.image = patch.build(BASE)

    def test_stock_refuses_service_and_candidate_admits_only_the_reserved_read(self):
        before, after = PolicyVM(BASE), PolicyVM(self.image)
        self.assertEqual(before.run(patch.OPERATION, payload=patch.ARGUMENT), 5)
        self.assertEqual(after.run(patch.OPERATION, payload=patch.ARGUMENT), 0)
        for level in (0, 1, 3, 4, 5):
            self.assertEqual(after.run(patch.OPERATION, payload=patch.ARGUMENT, level=level),
                             before.run(patch.OPERATION, payload=patch.ARGUMENT, level=level))
        for argument in (0, 1, 0xffffffff, patch.INDEX ^ 1):
            self.assertEqual(after.run(patch.OPERATION, payload=struct.pack('<I', argument)), 5)
        for width in (0, 1, 3, 5, 65535):
            self.assertEqual(after.run(patch.OPERATION, payload=patch.ARGUMENT, declared=width), 5)
        self.assertEqual(after.run(patch.OPERATION, payload=patch.ARGUMENT, input_pointer=0), 5)

    def test_every_native_operation_keeps_its_existing_policy(self):
        before, after = PolicyVM(BASE), PolicyVM(self.image)
        start = patch.original.ACCESS_TABLE - native.BASE
        for major, minor, _ in struct.iter_unpack('<HHI', BASE[start:start + patch.original.ACCESS_COUNT * 8]):
            for level in range(6):
                self.assertEqual(after.run((major, minor), level=level),
                                 before.run((major, minor), level=level), ((major, minor), level))

    def test_fallback_security_modes_preserve_existing_decisions(self):
        before, after = PolicyVM(BASE), PolicyVM(self.image)
        for operation in (patch.OPERATION, (6154, 5), (5412, 8), (65534, 1)):
            for level in range(6):
                for fallback in (0, 0x3f):
                    for security in (False, True):
                        self.assertEqual(after.run(operation, level=level, fallback=fallback, security=security),
                                         before.run(operation, level=level, fallback=fallback, security=security))

    def test_snapshot_reads_fixed_registers_and_native_lookup_for_shared_or_split_tasks(self):
        vm = OwnershipVM(self.image)
        for queues in ((0x2000E000,) * 4, (0x2000E000, 0x2000D000, 0x2000C000, 0x2000B000)):
            self.assertEqual(vm.request(queues=queues)[0], 0)
            self.assertEqual(vm.legacy_calls, 0)
        self.assertLessEqual(native.STACK - vm.stack_low, 192)

    def test_uninitialized_or_malformed_requests_refuse_without_register_writes(self):
        vm = OwnershipVM(self.image)
        for options in (dict(ready=False), dict(radio=False), dict(uart=False),
                        dict(argument=bytes(4)), dict(pointer=0), dict(declared=0)):
            self.assertEqual(vm.request(**options), (1, b''))
            self.assertEqual(vm.legacy_calls, 0)

    def test_other_authorization_levels_delegate_to_the_unchanged_native_handler(self):
        vm = OwnershipVM(self.image)
        for level in (0, 1, 3, 4, 5):
            self.assertIsNone(vm.request(level=level))
            self.assertEqual(vm.legacy_calls, 1)

    def test_only_reserved_sectors_change_and_native_footer_validates(self):
        patch.original.check_footer(self.image)
        differences = [n for n, pair in enumerate(zip(BASE, self.image)) if pair[0] != pair[1]]
        self.assertTrue(differences)
        self.assertTrue(all(0x20000 <= n < 0x40000 or 0x1e0000 <= n < 0x200000 for n in differences))
        with self.assertRaises(ValueError):
            patch.build(bytes(0x200000))


class OwnershipWorkerTests(flash.CollectorWorkerTests):
    @classmethod
    def setUpClass(cls):
        rows = json.loads((patch.OUTPUT / 'manifest.json').read_bytes())['packages']
        cls.metadata, cls.restore_metadata = rows['diagnostic'], rows['restore']
        cls.payload = (patch.OUTPUT / 'diagnostic' / cls.metadata['payload_filename']).read_bytes()
        cls.restore = (patch.OUTPUT / 'restore' / cls.restore_metadata['payload_filename']).read_bytes()
        cls.before = (patch.OUTPUT / 'diagnostic/expected-before.bin').read_bytes()
        cls.target = (patch.OUTPUT / 'diagnostic/target-full.bin').read_bytes()
        assert cls.before == BASE and cls.target == patch.build(BASE)
        vm = flash.CollectorFlashVM(cls.payload, stop_validated=True)
        assert vm.run() == 'validated' and not vm.erases and not vm.programs
        cls.snapshot = vm.validation_snapshot


if __name__ == '__main__':
    unittest.main(verbosity=2)
