"""Check exact native capacity access, reply layout and installer pair offline."""
import json
import struct
import unittest

import prepare_collector_capacity as capacity
import test_collector_read_workers as flash
from onboard_logger import inspect_bindings as native
from test_collector_diagnostics import BASE, FRAME, LINK, REGS, PolicyVM
from unicorn import arm_const as arm


class CapacityVM(native.NativeFixture):
    def __init__(self, image):
        super().__init__(image)
        self.cpu.mem_map(capacity.POOL & ~0xFFF, 0xA000)
        self.entry = struct.unpack_from('<I', image, capacity.DISPATCH + 4 - native.BASE)[0] & ~1
        self.cpu.hook_add(native.UC_HOOK_CODE, self.stub, begin=capacity.original.GET_LOGIN,
                          end=capacity.original.GET_LOGIN)
        self.cpu.hook_add(native.UC_HOOK_CODE, self.stub, begin=0x08045672, end=0x08045672)

    def stub(self, cpu, address, size, data):
        first = cpu.reg_read(arm.UC_ARM_REG_R0)
        if address == capacity.original.GET_LOGIN:
            assert first == LINK
            cpu.reg_write(arm.UC_ARM_REG_R0, self.level)
        else:
            self.provider_calls += 1
            total, free = self.heap
            info = struct.pack('<10I', total, 3, 0, 0, 20, 900, 0, max(total - free, 0), free, 64)
            self.write(cpu, 0, first, len(info), 0, None)
            cpu.mem_write(first, info)
        cpu.reg_write(arm.UC_ARM_REG_PC, cpu.reg_read(arm.UC_ARM_REG_LR))

    def hook(self, cpu, address, size, data):
        if address != native.CALLBACK:
            return super().hook(cpu, address, size, data)
        frame, result, length, pointer = [cpu.reg_read(register) for register in REGS]
        assert frame == FRAME and (result, length) in ((0, 29), (0, 32), (1, 0))
        self.reply = result, bytes(cpu.mem_read(pointer, length)) if length else b''
        cpu.reg_write(arm.UC_ARM_REG_PC, cpu.reg_read(arm.UC_ARM_REG_LR))

    def request(self, level=2, length=0, initialized=True, heap_ready=True, heap=(4000, 1000), mask=0):
        self.level, self.heap = level, heap
        self.done, self.reply, self.provider_calls = False, None, 0
        self.cpu.mem_write(FRAME, struct.pack('<IHHHHI', LINK, *capacity.CAPACITY, 0, length, 0))
        self.cpu.mem_write(capacity.HEAP_READY, struct.pack('<I', int(heap_ready)))
        self.cpu.mem_write(capacity.POOL + 1, bytes([1, int(initialized)]))
        for index in range(capacity.SLOT_COUNT):
            active = bool(mask & (1 << index))
            self.cpu.mem_write(capacity.POOL + 4 + capacity.SLOT_STRIDE * index, bytes([int(active)]))
        self.call(self.entry, FRAME, native.CALLBACK | 1)
        assert self.reply is not None
        return self.reply


class CapacityPolicy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.image = capacity.build(BASE)

    def test_only_two_zero_argument_getters_gain_service_access(self):
        baseline, previous, new = PolicyVM(BASE), PolicyVM(capacity.original.build(BASE)), PolicyVM(self.image)
        operations = (capacity.CAPACITY, capacity.SCHEDULER)
        for operation in operations:
            self.assertEqual(baseline.run(operation), 5)
            self.assertEqual(new.run(operation), 0)
            for length in (1, 4, 12, 65535):
                self.assertEqual(new.run(operation, declared=length), 5)
        start = capacity.original.ACCESS_TABLE - native.BASE
        table = BASE[start:start + capacity.original.ACCESS_COUNT * 8]
        for major, minor, _ in struct.iter_unpack('<HHI', table):
            for level in range(6):
                op = (major, minor)
                expected = 0 if op in operations and level == 2 else previous.run(op, level=level)
                self.assertEqual(new.run(op, level=level), expected, (op, level))

    def test_exact_native_advanced_dispatch_keeps_its_original_response(self):
        legacy, new = CapacityVM(BASE), CapacityVM(self.image)
        for heap in ((4000, 0), (4000, 3000), (2048, 2048)):
            expected = legacy.request(level=3, heap=heap)
            self.assertEqual(len(expected[1]), 29)
            self.assertEqual(new.request(level=3, heap=heap), expected)

    def test_service_reply_keeps_native_heap_fields_and_reports_all_eleven_slots(self):
        legacy, new = CapacityVM(BASE), CapacityVM(self.image)
        for mask in (0, 0x7FF, 0x555, *(1 << i for i in range(11))):
            heap = (16384, 6870)
            reply = new.request(mask=mask, heap=heap)
            self.assertEqual(reply, (0, legacy.request(level=3, heap=heap)[1] + struct.pack('<BH', 1, mask)))
            self.assertEqual(new.provider_calls, 1)

    def test_resource_read_refuses_early_before_uninitialized_subsystems(self):
        vm = CapacityVM(self.image)
        for arguments in (dict(initialized=False), dict(heap_ready=False), dict(length=4)):
            self.assertEqual(vm.request(**arguments), (1, b''))
            self.assertEqual(vm.provider_calls, 0)
        for heap in ((0, 0), (1000, 1001)):
            self.assertEqual(vm.request(heap=heap), (1, b''))
            self.assertEqual(vm.provider_calls, 1)


class CapacityWorkerTests(flash.CollectorWorkerTests):
    @classmethod
    def setUpClass(cls):
        manifest = json.loads((capacity.OUTPUT / 'manifest.json').read_text())['packages']
        cls.metadata, cls.restore_metadata = manifest['diagnostic'], manifest['restore']
        diagnostic, restore = capacity.OUTPUT / 'diagnostic', capacity.OUTPUT / 'restore'
        cls.payload = (diagnostic / cls.metadata['payload_filename']).read_bytes()
        cls.restore = (restore / cls.restore_metadata['payload_filename']).read_bytes()
        cls.before = (diagnostic / 'expected-before.bin').read_bytes()
        cls.target = (diagnostic / 'target-full.bin').read_bytes()
        assert cls.before == BASE and cls.target == capacity.build(BASE)
        vm = flash.CollectorFlashVM(cls.payload, stop_validated=True)
        assert vm.run() == 'validated' and not vm.erases and not vm.programs
        cls.snapshot = vm.validation_snapshot


if __name__ == '__main__':
    unittest.main(verbosity=2)
