"""Execute the fixed command-file link allocator and parser in isolation."""
import struct
import unittest

from onboard_logger import inspect_bindings as native
import prepare_collector_channel8 as profile
import prepare_collector_channel8_native as ordered
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS, UC_PROT_READ, UC_PROT_EXEC
from unicorn import arm_const as arm


POOL = 0xC068EC84
STRIDE, SLOTS = 0xC2C, 11
RAM_RANGES = ((0x20000000, 0x50000), (POOL & ~0xFFF, 0xA000))
ALLOCATE, RELEASE = 0x0807EAC2, 0x0807EB66
LOAD_TYPE, LOAD_COMMANDS, GET_COMMAND = 0x0807EBD2, 0x0807EC5A, 0x0807EE7E
FILE_NAME, HANDLE = 0x20012000, 0x1234
COMMAND_OUTPUT_SIZE = 0x232
PARSER_SCRATCH = ((0x2003C2D0, 0x2003C61C), (0x20043750, 0x20043850), (0x20045444, 0x20045484))
LOG, STAT, OPEN, READ, SEEK, CLOSE = 0x0803FA7C, 0x08051E0C, 0x08051C28, 0x08051C86, 0x08051DC4, 0x08051C48
ZERO, COPY, COPY_STRING = (0x08020248, 0x08020268), 0x080201B4, 0x080423DC
REGS = (arm.UC_ARM_REG_R0, arm.UC_ARM_REG_R1, arm.UC_ARM_REG_R2, arm.UC_ARM_REG_R3)


class CommandFileFixture(native.NativeFixture):
    def __init__(self, image, contents=b'', occupied=0, name=profile.COMMAND_PATH):
        # A write hook on the STRLS inside the parser's IT block changed its
        # following flags under this emulator. Compare the full RAM snapshots
        # instead, and keep exact write bounds on every modeled operation.
        self.cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
        self.cpu.ctl_set_cpu_model(arm.UC_CPU_ARM_CORTEX_M4)
        self.cpu.mem_map(native.BASE, 0x200000, UC_PROT_READ | UC_PROT_EXEC)
        self.cpu.mem_write(native.BASE, image)
        for address, length in RAM_RANGES:
            self.cpu.mem_map(address, length)
        self.cpu.hook_add(native.UC_HOOK_CODE, self.hook, begin=native.RETURN, end=native.CALLBACK)
        self.cpu.mem_write(POOL + 1, b'\1\1')
        for index in range(occupied):
            self.cpu.mem_write(POOL + index * STRIDE + 4, b'\1')
        self.name = name.encode('ascii')
        self.cpu.mem_write(FILE_NAME, self.name + b'\0')
        self.contents = contents
        self.selected = occupied
        self.opened = False
        self.position = 0
        self.operations = []
        self.log_lines = []
        for address in (LOG, STAT, OPEN, READ, SEEK, CLOSE, *ZERO, COPY, COPY_STRING):
            self.cpu.hook_add(native.UC_HOOK_CODE, self.stub, begin=address, end=address)

    def check_write(self, address, size):
        first = POOL + self.selected * STRIDE + 4
        assert (native.STACK - 8192 <= address and address + size <= native.STACK
                or native.OUTPUT <= address and address + size <= native.OUTPUT + COMMAND_OUTPUT_SIZE
                or self.selected < SLOTS and first <= address and address + size <= first + STRIDE
                or any(start <= address and address + size <= end for start, end in PARSER_SCRATCH)), hex(address)

    def copy(self, cpu, address, data):
        if data:
            self.check_write(address, len(data))
            cpu.mem_write(address, data)

    def fixed_path(self, cpu, address):
        assert bytes(cpu.mem_read(address, len(self.name) + 1)) == self.name + b'\0'

    def stub(self, cpu, address, size, data):
        r0, r1, r2, r3 = [cpu.reg_read(register) for register in REGS]
        if address == LOG:
            self.log_lines.append((r0, r2))
        elif address == STAT:
            assert r0 == 0
            self.fixed_path(cpu, r1)
            self.copy(cpu, r2, struct.pack('<I', len(self.contents)))
            self.operations.append(('stat', len(self.contents)))
            r0 = 1
        elif address == OPEN:
            assert r0 == 0 and r3 == 8 and not self.opened
            self.fixed_path(cpu, r2)
            self.copy(cpu, r1, struct.pack('<I', HANDLE))
            self.opened, self.position = True, 0
            self.operations.append(('open', 0))
            r0 = 1
        elif address == READ:
            assert r0 == HANDLE and self.opened and 0 < r1 <= 2048
            found = self.contents[self.position:self.position + r1]
            self.copy(cpu, r2, found)
            self.copy(cpu, r3, struct.pack('<I', len(found)))
            self.position += len(found)
            self.operations.append(('read', len(found)))
            r0 = 1
        elif address == SEEK:
            assert r0 == HANDLE and self.opened and r2 == 0 and 0 <= r1 <= len(self.contents)
            self.position = r1
            self.copy(cpu, r3, struct.pack('<I', r1))
            self.operations.append(('seek', r1))
            r0 = 1
        elif address == CLOSE:
            assert r0 == HANDLE and self.opened
            self.opened = False
            self.operations.append(('close', 0))
            r0 = 1
        elif address in ZERO:
            assert 0 <= r1 <= STRIDE
            self.copy(cpu, r0, bytes(r1))
        else:
            assert address in (COPY, COPY_STRING) and 0 <= r2 <= STRIDE
            value = bytes(cpu.mem_read(r1, r2))
            if address == COPY_STRING:
                value = value.split(b'\0', 1)[0].ljust(r2, b'\0')
            self.copy(cpu, r0, value)
        cpu.reg_write(arm.UC_ARM_REG_R0, r0)
        cpu.reg_write(arm.UC_ARM_REG_PC, cpu.reg_read(arm.UC_ARM_REG_LR))

    def run(self, entry, *arguments):
        before = [bytes(self.cpu.mem_read(address, length)) for address, length in RAM_RANGES]
        self.done = False
        for register, argument in zip(REGS, (*arguments, 0, 0, 0, 0)):
            self.cpu.reg_write(register, argument)
        self.cpu.reg_write(arm.UC_ARM_REG_SP, native.STACK)
        self.cpu.reg_write(arm.UC_ARM_REG_LR, native.RETURN | 1)
        self.cpu.emu_start(entry | 1, native.RETURN + 8, count=300000)
        assert self.done and self.cpu.reg_read(arm.UC_ARM_REG_SP) == native.STACK
        for (address, length), previous in zip(RAM_RANGES, before):
            after = bytes(self.cpu.mem_read(address, length))
            for offset, (old, new) in enumerate(zip(previous, after)):
                if old != new:
                    self.check_write(address + offset, 1)
        return self.cpu.reg_read(arm.UC_ARM_REG_R0)

    def allocate(self):
        result = self.run(ALLOCATE, native.OUTPUT)
        return result, int.from_bytes(self.cpu.mem_read(native.OUTPUT, 2), 'little')


class CommandFileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.image, _ = native.load()

    def test_fixed_link_pool_chooses_first_free_or_refuses_full(self):
        for occupied in range(SLOTS + 1):
            with self.subTest(occupied=occupied):
                vm = CommandFileFixture(self.image, occupied=occupied)
                self.assertEqual(vm.allocate(), (1, occupied) if occupied < SLOTS else (0, 0xFFFF))

    def test_native_loader_resolves_only_the_type_first_profile(self):
        for config, expected in ((profile.build_config(), 0), (ordered.build_config(), 1)):
            vm = CommandFileFixture(self.image, config)
            self.assertEqual(vm.allocate(), (1, 0))
            self.assertEqual(vm.run(LOAD_TYPE, 0, FILE_NAME), expected, vm.log_lines)
            self.assertFalse(vm.opened)
            self.assertTrue(any(name == 'read' and count > 0 for name, count in vm.operations))

    def test_full_parser_decodes_all_eight_exact_read_only_commands_and_releases_link(self):
        vm = CommandFileFixture(self.image, ordered.build_config(), occupied=2)
        self.assertEqual(vm.allocate(), (1, 2))
        self.assertEqual(vm.run(LOAD_COMMANDS, 2, FILE_NAME), 1, vm.log_lines)
        self.assertFalse(vm.opened)
        self.assertEqual([op for op, _ in vm.operations if op in ('open', 'close')],
                         ['open', 'close'])
        entry = POOL + 2 * STRIDE
        self.assertEqual(bytes(vm.cpu.mem_read(entry + 0x154, 1)), b'\x01')
        self.assertEqual(bytes(vm.cpu.mem_read(entry + 0x19F, 1)), bytes([len(profile.READS)]))
        for index, (_, operation, name, width) in enumerate(profile.READS):
            with self.subTest(command=name):
                self.assertEqual(vm.run(GET_COMMAND, 2, 0, index, native.OUTPUT), 1, vm.log_lines)
                command = bytes(vm.cpu.mem_read(native.OUTPUT, COMMAND_OUTPUT_SIZE))
                self.assertEqual(command[:32].split(b'\0', 1)[0], b'Main')
                self.assertEqual(struct.unpack_from('<4H', command, 0x20), (40, *operation, 0))
                self.assertEqual(struct.unpack_from('<H', command, 0x12C), (width,))
                self.assertEqual(command[0x12E:0x12E + width], bytes(width))
        self.assertFalse(any(level >= 2 for level, _ in vm.log_lines), vm.log_lines)
        vm.cpu.mem_write(native.OUTPUT, struct.pack('<H', 2))
        self.assertEqual(vm.run(RELEASE, native.OUTPUT), 1)
        self.assertEqual(bytes(vm.cpu.mem_read(entry + 4, 2)), b'\0\0')
        self.assertEqual(bytes(vm.cpu.mem_read(native.OUTPUT, 2)), b'\xff\xff')
        self.assertEqual(vm.allocate(), (1, 2))


if __name__ == '__main__':
    unittest.main(verbosity=2)
