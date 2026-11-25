"""Execute the scoped collector entry and immutable profile in the native image."""
import struct
import unittest

import prepare_collector_recording as patch
from test_collector_acquisition_route import AcquisitionFixture, CONTEXT, FRAME, INPUT, REGS
from test_collector_command_file import (CommandFileFixture, FILE_NAME, GET_COMMAND, LOAD_COMMANDS,
                                         LOAD_TYPE, RELEASE, COMMAND_OUTPUT_SIZE)
from test_collector_diagnostics import PolicyVM
from onboard_logger import inspect_bindings as native
from unicorn import arm_const as arm


SLOT = patch.profile.SLOT


class RecordingFixture(AcquisitionFixture):
    settings_stack_bytes = 512

    def __init__(self, image, *, channel=SLOT, state=0, level=2):
        super().__init__(image, channel, state)
        self.context = CONTEXT + 0xE40 * SLOT
        self.cpu.mem_write(self.context + 4, b'\1')
        self.cpu.mem_write(self.context + 0x88, patch.profile.BASE_PATH + b'\0')
        self.cpu.mem_write(self.context + 0x341, b'\1\1\0\0')
        self.cpu.mem_write(self.context + 0x348, struct.pack('<3I', *patch.profile.TIMING))
        r = patch.records
        self.values = {patch.original.GET_LOGIN: level, r.CHANNEL_INTERNAL: 0, r.CHANNEL_USED: 1,
                       r.POWER: 1, r.STATE: 2, r.ERROR: 0, r.DRIVER_OWNER: 0}
        for address in self.values:
            self.cpu.hook_add(native.UC_HOOK_CODE, self.runtime, begin=address, end=address)
        # The memory-write hook interferes with the native strncpy IT block
        # in this emulator. Keep the real config reader and model its copy.
        self.cpu.hook_add(native.UC_HOOK_CODE, self.copy_string, begin=0x080423DC, end=0x080423DC)

    def runtime(self, cpu, address, size, user):
        cpu.reg_write(REGS[0], self.values[address])
        cpu.reg_write(arm.UC_ARM_REG_PC, cpu.reg_read(arm.UC_ARM_REG_LR))

    def copy_string(self, cpu, address, size, user):
        dst, src, width = (cpu.reg_read(register) for register in REGS[:3])
        assert width == 64 and native.STACK - 512 <= dst < dst + width <= native.STACK
        assert self.context + 0x88 <= src <= self.context + 0x88 + 3 * 0xD0
        raw = bytes(cpu.mem_read(src, width)).split(b'\0', 1)[0]
        cpu.mem_write(dst, raw.ljust(width, b'\0'))
        cpu.reg_write(arm.UC_ARM_REG_PC, cpu.reg_read(arm.UC_ARM_REG_LR))

    def request(self, operation, *, width=4, pointer=INPUT):
        self.cpu.mem_write(FRAME, struct.pack('<IHHHHI', 0, *operation, 0, width, pointer))
        self.call(patch.ACQUIRE, FRAME, native.CALLBACK | 1)
        assert self.reply is not None
        return self.reply, self.posts


class RecordingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.baseline, _ = native.load()
        cls.candidate = patch.build(cls.baseline, patch.recovery.prior_records())

    def test_pinned_profile_runs_stock_parser_despite_other_filesystem_bytes(self):
        vm = CommandFileFixture(self.candidate, b'file was replaced')
        self.assertEqual(vm.allocate(), (1, 0))
        self.assertEqual(vm.run(LOAD_TYPE, 0, FILE_NAME), 1)
        self.assertEqual(vm.run(LOAD_COMMANDS, 0, FILE_NAME), 1)
        self.assertEqual(vm.operations, [])
        for index, (_, operation, _, width) in enumerate(patch.profile.READS):
            self.assertEqual(vm.run(GET_COMMAND, 0, 0, index, native.OUTPUT), 1)
            data = bytes(vm.cpu.mem_read(native.OUTPUT, COMMAND_OUTPUT_SIZE))
            self.assertEqual(data[:32].split(b'\0', 1)[0], b'Main')
            self.assertEqual(struct.unpack_from('<4H', data, 0x20), (40, *operation, 0))
            self.assertEqual(struct.unpack_from('<H', data, 0x12C), (width,))
            self.assertEqual(data[0x12E:0x12E + width], bytes(width))
        self.assertEqual(vm.run(GET_COMMAND, 0, 0, len(patch.profile.READS), native.OUTPUT), 0)
        vm.cpu.mem_write(native.OUTPUT, b'\0\0')
        self.assertEqual(vm.run(RELEASE, native.OUTPUT), 1)
        self.assertEqual(vm.allocate(), (1, 0))

    def test_non_owned_path_still_uses_original_file_parser(self):
        vm = CommandFileFixture(self.candidate, patch.contents(), name='Configs/RoboMowerProbeOther.jbor')
        self.assertEqual(vm.allocate(), (1, 0))
        self.assertEqual(vm.run(LOAD_TYPE, 0, FILE_NAME), 1)
        self.assertEqual(vm.run(LOAD_COMMANDS, 0, FILE_NAME), 1)
        self.assertEqual([op for op, _ in vm.operations if op in ('open', 'close')], ['open', 'close'] * 2)

    def test_access_is_exact_channel_service_only(self):
        stock, candidate = PolicyVM(self.baseline), PolicyVM(self.candidate)
        payload = struct.pack('<I', SLOT)
        for op in (patch.START, patch.STOP):
            for level in (0, 1, 3, 4, 5):
                self.assertEqual(candidate.run(op, level=level, payload=payload),
                                 stock.run(op, level=level, payload=payload))
            self.assertEqual(candidate.run(op, payload=payload), 0)
            for other in (0, 7, 9, 10, 0xFFFFFFFF):
                self.assertEqual(candidate.run(op, payload=struct.pack('<I', other)), 5)
            for length in (0, 3, 5):
                self.assertEqual(candidate.run(op, payload=payload, declared=length), 5)
            self.assertEqual(candidate.run(op, payload=payload, input_pointer=0), 5)
        self.assertEqual(candidate.run((5612, 7), payload=payload), 5)
        self.assertEqual(candidate.run((5412, 9), payload=payload), 5)
        for direction in (patch.recovery.cas.APPLY, patch.recovery.cas.RESTORE):
            self.assertEqual(candidate.run(patch.recovery.OP, payload=patch.recovery.arguments(direction)), 0)

    def test_native_start_and_stop_use_the_exact_runtime_profile(self):
        self.assertEqual(RecordingFixture(self.candidate).request(patch.START), (0, [(0, SLOT)]))
        self.assertEqual(RecordingFixture(self.candidate, state=6).request(patch.STOP), (0, [(9, SLOT)]))
        self.assertEqual(RecordingFixture(self.candidate, state=6).request(patch.START), (1, []))
        self.assertEqual(RecordingFixture(self.candidate).request(patch.STOP), (1, []))
        self.assertEqual(RecordingFixture(self.candidate, channel=9, level=3).request(patch.START), (0, [(0, 9)]))
        self.assertEqual(RecordingFixture(self.candidate, channel=9).request(patch.START), (1, []))
        r = patch.records
        for address, value in ((r.CHANNEL_INTERNAL, 1), (r.CHANNEL_USED, 0), (r.POWER, 0),
                               (r.STATE, 5), (r.ERROR, 1), (r.DRIVER_OWNER, 1)):
            vm = RecordingFixture(self.candidate)
            vm.values[address] = value
            self.assertEqual(vm.request(patch.START), (1, []))
        for offset, value in ((0x341, b'\0'), (0x343, b'\1'), (0x344, b'\1'), (0x88, b'X'),
                              (0x34C, struct.pack('<I', 0)), (0x34C, struct.pack('<I', 13)),
                              (0x350, struct.pack('<I', 2)), (0xD4, b'\1')):
            vm = RecordingFixture(self.candidate)
            vm.cpu.mem_write(vm.context + offset, value)
            self.assertEqual(vm.request(patch.START), (1, []), hex(offset))


if __name__ == '__main__':
    unittest.main(verbosity=2)
