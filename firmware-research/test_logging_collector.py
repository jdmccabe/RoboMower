"""Native parser, access, cache and bounded-flush checks without hardware."""
import struct
import unittest
import inspect
import textwrap

import logging_collector_profile as profile
import prepare_logging_collector as patch
from test_collector_diagnostics import PolicyVM, BASE, LINK
from test_collector_command_file import (CommandFileFixture, FILE_NAME, LOAD_TYPE,
    LOAD_COMMANDS, GET_COMMAND, COMMAND_OUTPUT_SIZE, RELEASE)
from test_collector_acquisition_route import AcquisitionFixture, FRAME, INPUT, REGS
from test_collector_flush_boundary import FlushFixture
from test_collector_record_v2 import ProductionRoute
import test_collector_channel_settings as settings
import test_collector_command_file as file_fixture
from onboard_logger import inspect_bindings as native
from unicorn import arm_const as arm


def larger_file_runner():
    # Fifteen commands need more instructions than the original eight-command
    # fixture. Keep every original write check, return check and file stub.
    source = textwrap.dedent(inspect.getsource(CommandFileFixture.run))
    assert source.count('count=300000') == 1
    namespace = dict(vars(file_fixture))
    exec(compile(source.replace('count=300000', 'count=600000'),
                 __file__ + ':longer_native_profile', 'exec'), namespace)
    return namespace['run']


class LargerProfileFile(CommandFileFixture):
    run = larger_file_runner()


def before():
    return patch.access.build(patch.access.c1.build(BASE))


def group_and_records():
    group = bytes(settings.SettingsFixture(BASE).settings)
    return group, [group[settings.offset(i):settings.offset(i) + 84] for i in range(12)]


def configure(cpu):
    base = patch.CONTEXT
    cpu.mem_write(base, bytes(0x354))
    cpu.mem_write(base + 4, b'\1')
    cpu.mem_write(base + 0x88, profile.BASE_PATH.ljust(64, b'\0'))
    cpu.mem_write(base + 0x341, b'\1\1\1\1')
    cpu.mem_write(base + 0x348, struct.pack('<3I', *profile.TIMING))


class Acquisition(AcquisitionFixture):
    def __init__(self, image, *, state=0, level=2):
        super().__init__(image, 8, state)
        configure(self.cpu)
        self.values = {patch.native.GET_LOGIN: level, patch.POWER: 1, patch.STATE: 2,
                       patch.ERROR: 0, patch.DRIVER: 0}
        for address in self.values:
            self.cpu.hook_add(native.UC_HOOK_CODE, self.getter, begin=address, end=address)

    def getter(self, cpu, address, size, user):
        cpu.reg_write(REGS[0], self.values[address])
        cpu.reg_write(arm.UC_ARM_REG_PC, cpu.reg_read(arm.UC_ARM_REG_LR))

    def request(self, operation):
        self.cpu.mem_write(FRAME, struct.pack('<IHHHHI', LINK, *operation, 0, 4, INPUT))
        self.call(patch.ACQUIRE, FRAME, native.CALLBACK | 1)
        return self.reply, self.posts


class Maintenance(FlushFixture):
    def __init__(self, image, cycle, *, state=6, busy=0, level=5):
        super().__init__(image, state=state, active=0, busy=busy, length=512, locked=True)
        configure(self.cpu)
        self.cpu.mem_write(patch.CONTEXT + 0xBF0, struct.pack('<I', cycle))
        self.level = level
        self.received = None
        self.cpu.hook_add(native.UC_HOOK_CODE, self.receipt_getter,
                          begin=patch.native.GET_LOGIN, end=patch.native.GET_LOGIN)
        self.cpu.hook_add(native.UC_HOOK_CODE, self.receipt_getter,
                          begin=patch.COUNTER, end=patch.COUNTER)

    def receipt_getter(self, cpu, address, size, user):
        r0, r1 = (cpu.reg_read(r) for r in REGS[:2])
        if address == patch.COUNTER:
            assert r1 == 40 and native.STACK - 64 <= r0 <= native.STACK - 8
            cpu.mem_write(r0, struct.pack('<II', 77, 1234567890))
            result = 1
        else:
            assert r0 == LINK
            result = self.level
        cpu.reg_write(REGS[0], result)
        cpu.reg_write(arm.UC_ARM_REG_PC, cpu.reg_read(arm.UC_ARM_REG_LR))

    def hook(self, cpu, address, size, user):
        if address != native.CALLBACK:
            return super().hook(cpu, address, size, user)
        frame, status, count, pointer = (cpu.reg_read(r) for r in REGS)
        assert frame == FRAME and (status, count) in ((0, 16), (1, 0))
        self.reply = status
        self.received = bytes(cpu.mem_read(pointer, count)) if count else None
        cpu.reg_write(arm.UC_ARM_REG_PC, cpu.reg_read(arm.UC_ARM_REG_LR))

    def request(self):
        data = profile.arguments(profile.TICK)
        self.cpu.mem_write(INPUT, data)
        self.cpu.mem_write(FRAME, struct.pack('<IHHHHI', LINK, *profile.CONTROL, 0, len(data), INPUT))
        self.call(patch.SETTINGS, FRAME, native.CALLBACK | 1)
        return self.reply, self.received


class LoggingCollector(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.before = before()
        cls.group, records = group_and_records()
        cls.image = patch.build(cls.before, records)

    def test_real_file_parser_loads_exact_sensor_arguments_and_maintenance(self):
        vm = LargerProfileFile(self.image, profile.build_config(), name=profile.COMMAND_PATH)
        self.assertEqual(vm.allocate(), (1, 0))
        self.assertEqual(vm.run(LOAD_TYPE, 0, FILE_NAME), 1)
        self.assertEqual(vm.run(LOAD_COMMANDS, 0, FILE_NAME), 1)
        self.assertFalse(vm.opened)
        for index, command in enumerate(profile.commands()):
            self.assertEqual(vm.run(GET_COMMAND, 0, 0, index, native.OUTPUT), 1)
            raw = bytes(vm.cpu.mem_read(native.OUTPUT, COMMAND_OUTPUT_SIZE))
            payload, template = bytes.fromhex(command['payload']), bytes.fromhex(command['expectedRsp'])
            self.assertEqual(raw[:32].split(b'\0', 1)[0], b'Main')
            self.assertEqual(struct.unpack_from('<4H', raw, 0x20),
                             (40, int(command['msgType']), int(command['subCmd']), len(payload)))
            self.assertEqual(raw[0x28:0x28 + len(payload)], payload)
            self.assertEqual(struct.unpack_from('<H', raw, 0x12C), (len(template),))
            self.assertEqual(raw[0x12E:0x12E + len(template)], template)
        self.assertEqual(vm.run(GET_COMMAND, 0, 0, len(profile.commands()), native.OUTPUT), 0)
        vm.cpu.mem_write(native.OUTPUT, bytes(2))
        self.assertEqual(vm.run(RELEASE, native.OUTPUT), 1)
        self.assertEqual([op for op, _ in vm.operations if op in ('open', 'close')], ['open', 'close'] * 2)

    def test_access_only_changes_fixed_control_and_channel8_shapes(self):
        old, new = PolicyVM(self.before), PolicyVM(self.image)
        for mode in (1, 2, 3):
            raw = profile.arguments(mode)
            for role in range(6):
                expected = 0 if role == 2 or mode == 3 else old.run(profile.CONTROL, level=role, payload=raw)
                self.assertEqual(new.run(profile.CONTROL, level=role, payload=raw), expected)
            for width in (0, 4, 7, 9, 52):
                self.assertEqual(new.run(profile.CONTROL, payload=raw, declared=width), 5)
            self.assertEqual(new.run(profile.CONTROL, payload=raw, input_pointer=0), 5)
        for op in ((5612, 1), (5612, 2), (5412, 10)):
            self.assertEqual(new.run(op, payload=struct.pack('<I', 8)), 0)
            for index in (0, 7, 9, 10, 0xffffffff):
                self.assertEqual(new.run(op, payload=struct.pack('<I', index)), 5)
        for op in ((4804, 3), (5412, 8), (5412, 9), (5090, 0), (5090, 3), (4586, 0)):
            for role in range(6):
                self.assertEqual(new.run(op, level=role, payload=bytes(12)), old.run(op, level=role, payload=bytes(12)))

    def test_apply_restore_preserve_every_other_record_and_all_padding(self):
        group = bytearray(self.group)
        for i in range(12):
            for pad in (1, 2, 3, 83):
                group[settings.offset(i) + pad] = (i + pad + 65) & 255
        vm = ProductionRoute(self.image, group)
        original, validity = vm.cache_snapshot()
        offset = vm.slot - settings.CACHE
        replacement = bytearray(profile.channel_record())
        for pad in (1, 2, 3, 83):
            replacement[pad] = original[offset + pad]
        self.assertEqual(vm.request(profile.arguments(1)), 0)
        self.assertEqual(vm.cache_snapshot(), (original[:offset] + replacement + original[offset + 84:], validity))
        self.assertEqual(vm.request(profile.arguments(1)), 1)
        self.assertEqual(vm.request(profile.arguments(2), overrides={patch.USED: 1}), 0)
        self.assertEqual(vm.cache_snapshot(), (original, validity))
        self.assertEqual(vm.request(profile.arguments(2)), 1)
        self.assertEqual(vm.notifications, 2)

    def test_cache_drift_or_invalid_byte_refuses_without_save(self):
        for index in range(12):
            for invalid in (False, True):
                with self.subTest(index=index, invalid=invalid):
                    vm = ProductionRoute(self.image, self.group)
                    address = vm.group + settings.offset(index)
                    if invalid:
                        byte, bit = divmod(address + 83 - settings.CACHE, 8)
                        vm.cpu.mem_write(settings.VALIDITY + byte, bytes([255 ^ (1 << bit)]))
                    else:
                        vm.cpu.mem_write(address + 4, bytes([vm.cpu.mem_read(address + 4, 1)[0] ^ 1]))
                    previous = vm.cache_snapshot()
                    self.assertEqual(vm.request(profile.arguments(1)), 1)
                    self.assertEqual(vm.cache_snapshot(), previous)
                    self.assertEqual(vm.notifications, 0)

    def test_settings_require_released_stationary_active_idle_channel(self):
        for fn, value in ((patch.POWER, 4), (patch.STATE, 1), (patch.ERROR, 1),
                          (patch.DRIVER, 1), (patch.INTERNAL, 1), (patch.CHANNEL_STATE, 6)):
            vm = ProductionRoute(self.image, self.group)
            previous = vm.cache_snapshot()
            self.assertEqual(vm.request(profile.arguments(1), overrides={fn: value}), 1)
            self.assertEqual(vm.cache_snapshot(), previous)
        self.assertEqual(ProductionRoute(self.image, self.group).request(
            profile.arguments(1), overrides={patch.STATE: 5}), 0)

    def test_native_loader_autostarts_only_the_owned_channel_and_zero_means_unlimited(self):
        vm = settings.SettingsFixture(self.image)
        group = bytearray(self.group)
        offset = settings.offset(8)
        group[offset:offset + 84] = profile.channel_record()
        contexts = vm.load_channels(group)
        self.assertEqual(contexts[8][0x341:0x345], b'\1\1\1\1')
        self.assertEqual(contexts[8][0x348:0x354], struct.pack('<3I', *profile.TIMING))
        vm.done = False
        vm.call(0x080B755C)
        self.assertEqual([(event, index) for event, index, _ in vm.events], [(0, 8)])
        vm.cpu.reg_write(arm.UC_ARM_REG_R4, patch.CONTEXT)
        vm.cpu.reg_write(arm.UC_ARM_REG_R7, patch.CONTEXT + 0xBDC)
        vm.cpu.emu_start(0x080B7B43, 0x080B7B50, count=12)
        self.assertEqual(bytes(vm.cpu.mem_read(patch.CONTEXT + 0xBE4, 4)), b'\xff' * 4)

    def test_native_start_stop_dispatch_and_profile_drift(self):
        for state in (2, 5):
            vm = Acquisition(self.image)
            vm.values[patch.STATE] = state
            self.assertEqual(vm.request((5612, 1)), (0, [(0, 8)]))
        self.assertEqual(Acquisition(self.image, state=6).request((5612, 2)), (0, [(9, 8)]))
        for address, value in ((patch.POWER, 4), (patch.STATE, 1), (patch.ERROR, 1), (patch.DRIVER, 1)):
            vm = Acquisition(self.image)
            vm.values[address] = value
            self.assertEqual(vm.request((5612, 1)), (1, []))
        for offset in (0, 4, 0x88, 0xD4, 0x1A4, 0x274, 0x341, 0x342, 0x343, 0x344, 0x348, 0x34C, 0x350):
            vm = Acquisition(self.image)
            address = patch.CONTEXT + offset
            vm.cpu.mem_write(address, bytes([vm.cpu.mem_read(address, 1)[0] ^ 1]))
            self.assertEqual(vm.request((5612, 1)), (1, []), hex(offset))

    def test_native_maintenance_flush_is_bounded_and_receipt_is_not_persistence(self):
        for cycle in (0, 1, 11, 12, 13, 24, 1200, 0xfffffff0, 0xffffffff):
            with self.subTest(cycle=cycle):
                vm = Maintenance(self.image, cycle)
                status, raw = vm.request()
                self.assertEqual(status, 0)
                value = profile.receipt(raw)
                flush = cycle > 0 and cycle % 12 == 0
                self.assertEqual(value['flush_requested'], flush)
                self.assertEqual(value['flush_api_accepted'], flush)
                self.assertEqual(value['collector_cycle'], cycle)
                self.assertEqual(value['application_restarts'], 77)
                self.assertEqual(value['login_level'], 5)
                self.assertFalse(value['persistence_verified'])
                self.assertEqual(len(vm.posts), int(flush))
        vm = Maintenance(self.image, 12, busy=1)
        self.assertEqual(vm.request()[0], 0)
        self.assertEqual(vm.posts, [])  # Native API may acknowledge without a buffer swap.
        for state in (0, 3, 8):
            vm = Maintenance(self.image, 12, state=state)
            self.assertEqual(vm.request(), (1, None))
            self.assertEqual(vm.posts, [])

    def test_footer_exact_sectors_and_preserved_c1_connection_guard(self):
        from test_native_autofota_guard import fixture
        patch.native.check_footer(self.image)
        self.assertEqual(fixture.GuardVM(self.image).run(), fixture.GuardVM(self.before).run())
        self.assertTrue(all(0x20000 <= i < 0x40000 or 0x1E0000 <= i < 0x200000
                            for i, (a, b) in enumerate(zip(self.before, self.image)) if a != b))
        with self.assertRaises(ValueError):
            patch.build(BASE, group_and_records()[1])


if __name__ == '__main__':
    unittest.main(verbosity=2)
