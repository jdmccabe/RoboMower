"""Qualify the fixed service write route without connecting to the mower."""
import json
import struct
import unittest

import prepare_collector_record_trial as patch
import test_collector_read_workers as flash
from test_collector_diagnostics import BASE, LINK, PolicyVM
from test_collector_record_cas import GuardedStore, native, records, settings
from unicorn import arm_const as arm


class NativeRoute(GuardedStore):
    def __init__(self, image, group):
        super().__init__(image, group)
        self.handler = struct.unpack_from('<I', image, patch.DISPATCH + 4 - native.BASE)[0] & ~1
        self.called = []
        self.legacy_calls = 0
        for fn in (patch.original.GET_LOGIN, patch.POWER, patch.STATE, patch.ERROR, patch.DRIVER_OWNER,
                   patch.CHANNEL_INTERNAL, patch.CHANNEL_STATE, patch.CHANNEL_USED):
            self.cpu.hook_add(native.UC_HOOK_CODE, self.getter, begin=fn, end=fn)
        self.cpu.hook_add(native.UC_HOOK_CODE, self.legacy, begin=patch.LEGACY, end=patch.LEGACY)

    def legacy(self, cpu, address, size, data):
        frame, callback = (cpu.reg_read(register) for register in settings.REGS[:2])
        assert frame == settings.FRAME and callback == native.CALLBACK | 1
        self.legacy_calls += 1

    def getter(self, cpu, address, size, data):
        first, second = (cpu.reg_read(register) for register in settings.REGS[:2])
        if address == patch.original.GET_LOGIN:
            assert first == LINK
        elif address in (patch.CHANNEL_INTERNAL, patch.CHANNEL_STATE, patch.CHANNEL_USED):
            assert first == 8
        value = self.inputs[address]
        if address == patch.CHANNEL_STATE:
            self.write(cpu, 0, second, 1, value, None)
            cpu.mem_write(second, bytes([value]))
            value = self.state_query_succeeds
        self.called.append(address)
        cpu.reg_write(arm.UC_ARM_REG_R0, value)
        cpu.reg_write(arm.UC_ARM_REG_PC, cpu.reg_read(arm.UC_ARM_REG_LR))

    def hook(self, cpu, address, size, data):
        if address != native.CALLBACK:
            return super().hook(cpu, address, size, data)
        frame, result, length, _ = [cpu.reg_read(register) for register in settings.REGS]
        assert frame == settings.FRAME and length == 0 and result in (0, 1)
        self.reply = result
        cpu.reg_write(arm.UC_ARM_REG_PC, cpu.reg_read(arm.UC_ARM_REG_LR))

    def request(self, payload, *, level=2, overrides=None, state_query_succeeds=1):
        self.inputs = {patch.original.GET_LOGIN: level, patch.POWER: 1, patch.STATE: 2, patch.ERROR: 0,
                       patch.DRIVER_OWNER: 0, patch.CHANNEL_INTERNAL: 0, patch.CHANNEL_STATE: 0, patch.CHANNEL_USED: 0}
        self.inputs.update(overrides or {})
        self.state_query_succeeds = state_query_succeeds
        self.done, self.reply = False, None
        self.cpu.mem_write(settings.FRAME, struct.pack('<IHHHHI', LINK, *patch.OP, 0, len(payload), settings.PAYLOAD))
        self.cpu.mem_write(settings.PAYLOAD, payload.ljust(12, b'\0'))
        cpu = self.cpu
        cpu.reg_write(arm.UC_ARM_REG_R0, settings.FRAME)
        cpu.reg_write(arm.UC_ARM_REG_R1, native.CALLBACK | 1)
        cpu.reg_write(arm.UC_ARM_REG_SP, native.STACK)
        cpu.reg_write(arm.UC_ARM_REG_LR, native.RETURN | 1)
        cpu.emu_start(self.handler | 1, native.RETURN + 8, count=180000)
        assert self.done and self.reply is not None and not self.locked
        assert cpu.reg_read(arm.UC_ARM_REG_SP) == native.STACK
        return self.reply


class RecordRouteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.group = bytes(settings.SettingsFixture(BASE).settings)
        cls.image = patch.build(BASE, records(cls.group))

    def test_only_two_exact_payloads_change_service_authorization(self):
        baseline = PolicyVM(patch.snapshot.build(BASE))
        updated = PolicyVM(self.image)
        for direction in (patch.cas.APPLY, patch.cas.RESTORE):
            payload = patch.arguments(direction)
            for level in range(6):
                self.assertEqual(updated.run(patch.OP, level=level, payload=payload),
                                 0 if level == 2 else baseline.run(patch.OP, level=level, payload=payload))
            for length in (0, 4, 7, 9, 52, 65535):
                self.assertEqual(updated.run(patch.OP, declared=length, payload=payload), 5)
            self.assertEqual(updated.run(patch.OP, input_pointer=0, payload=payload), 5)
        for payload in (bytes(8), struct.pack('<II', patch.TOKEN, 0), struct.pack('<II', patch.TOKEN, 3)):
            self.assertEqual(updated.run(patch.OP, payload=payload), 5)
        start = patch.original.ACCESS_TABLE - native.BASE
        for family, command, _ in struct.iter_unpack('<HHI', BASE[start:start + 8 * patch.original.ACCESS_COUNT]):
            for level in range(6):
                self.assertEqual(updated.run((family, command), level=level), baseline.run((family, command), level=level))

    def test_runtime_conditions_refuse_before_touching_cache(self):
        vm = NativeRoute(self.image, self.group)
        before = vm.cache_snapshot()
        payload = patch.arguments(patch.cas.APPLY)
        for function, value in ((patch.POWER, 0), (patch.STATE, 5), (patch.ERROR, 1), (patch.DRIVER_OWNER, 1),
                                (patch.CHANNEL_INTERNAL, 1), (patch.CHANNEL_STATE, 7), (patch.CHANNEL_USED, 1)):
            with self.subTest(function=hex(function)):
                self.assertEqual(vm.request(payload, overrides={function: value}), 1)
        self.assertEqual(vm.request(payload, state_query_succeeds=0), 1)
        self.assertEqual(vm.request(payload[:4]), 1)
        self.assertEqual(vm.cache_snapshot(), before)
        self.assertEqual(vm.acquisitions, 0)

    def test_dispatch_applies_and_restores_exactly_one_record(self):
        vm = NativeRoute(self.image, self.group)
        cache, validity = vm.cache_snapshot()
        apply, restore = [patch.arguments(mode) for mode in (patch.cas.APPLY, patch.cas.RESTORE)]
        self.assertEqual(vm.request(apply), 0)
        offset = vm.slot - settings.CACHE
        expected = cache[:offset] + settings.profile.channel_record() + cache[offset + settings.RECORD_BYTES:]
        self.assertEqual(vm.cache_snapshot(), (expected, validity))
        self.assertEqual(vm.request(apply), 1)
        self.assertEqual(vm.request(restore, overrides={patch.CHANNEL_USED: 1}), 0)
        self.assertEqual(vm.cache_snapshot(), (cache, validity))
        self.assertEqual(vm.request(restore), 1)
        self.assertEqual(vm.notifications, 2)

    def test_original_advanced_handler_and_changed_sectors(self):
        old, updated = (NativeRoute(image, self.group) for image in (BASE, self.image))
        invalid_legacy_payload = bytes(8)
        self.assertEqual(updated.request(invalid_legacy_payload, level=3), old.request(invalid_legacy_payload, level=3))
        self.assertEqual(updated.legacy_calls, 1)
        self.assertEqual(updated.acquisitions, 0)
        changes = [i for i, (a, b) in enumerate(zip(BASE, self.image)) if a != b]
        self.assertTrue(all(0x20000 <= i < 0x40000 or 0x1E0000 <= i < 0x200000 for i in changes))


class RecordWorkerTests(flash.CollectorWorkerTests):
    @classmethod
    def setUpClass(cls):
        manifest = json.loads((patch.OUTPUT / 'manifest.json').read_text())['packages']
        cls.metadata, cls.restore_metadata = manifest['diagnostic'], manifest['restore']
        diagnostic, restore = patch.OUTPUT / 'diagnostic', patch.OUTPUT / 'restore'
        cls.payload = (diagnostic / cls.metadata['payload_filename']).read_bytes()
        cls.restore = (restore / cls.restore_metadata['payload_filename']).read_bytes()
        cls.before = (diagnostic / 'expected-before.bin').read_bytes()
        cls.target = (diagnostic / 'target-full.bin').read_bytes()
        assert cls.before == BASE and cls.target == patch.build(BASE, patch.prior_records())
        vm = flash.CollectorFlashVM(cls.payload, stop_validated=True)
        assert vm.run() == 'validated' and not vm.erases and not vm.programs
        cls.snapshot = vm.validation_snapshot


if __name__ == '__main__':
    unittest.main(verbosity=2)
