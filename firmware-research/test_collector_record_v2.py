"""Run the corrected candidate against the compiled initialization layout."""
import json
import struct
import unittest

import prepare_collector_record_v2 as v2
import test_collector_record_trial as first
from test_collector_diagnostics import BASE
from unicorn import arm_const as arm


native, settings = first.native, first.settings
CAS = v2.cas


def native_extent():
    cpu = native.Uc(native.UC_ARCH_ARM, native.UC_MODE_THUMB | native.UC_MODE_MCLASS)
    cpu.ctl_set_cpu_model(arm.UC_CPU_ARM_CORTEX_M4)
    cpu.mem_map(native.BASE, 0x200000, native.UC_PROT_READ | native.UC_PROT_EXEC)
    cpu.mem_write(native.BASE, BASE)
    cpu.mem_map(0x20000000, 0x50000)
    cpu.reg_write(arm.UC_ARM_REG_SP, native.STACK)
    cpu.reg_write(arm.UC_ARM_REG_R6, CAS.CONTEXT)
    cpu.reg_write(arm.UC_ARM_REG_R7, 0x20020000)
    stop = 0x08037E94
    cpu.emu_start(0x08037E54 | 1, stop, count=30000)
    assert cpu.reg_read(arm.UC_ARM_REG_PC) == stop
    return cpu.reg_read(arm.UC_ARM_REG_R4)


class ProductionRoute(first.NativeRoute):
    def __init__(self, image, group):
        super().__init__(image, group)
        extent = v2.cache_extent(BASE)
        self.cpu.mem_write(settings.CACHE + self.total, b'\xa5' * (extent - self.total))
        self.total = extent
        bitmap = (extent >> 3) + 1
        self.cpu.mem_write(settings.VALIDITY + self.validity_bytes, b'\xff' * (bitmap - self.validity_bytes))
        self.validity_bytes = bitmap
        self.cpu.mem_write(CAS.CONTEXT + 8, struct.pack('<I', extent))


class ProductionLayout(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.group = bytes(settings.SettingsFixture(BASE).settings)
        cls.old = v2.first.build(BASE, first.records(cls.group))
        cls.image = v2.build(BASE, first.records(cls.group))

    def test_compiled_settings_init_accounts_for_actual_padding(self):
        self.assertEqual(native_extent(), v2.cache_extent(BASE))
        self.assertEqual(native_extent(), 17449)

    def test_original_guard_refuses_real_cache_extent_and_corrected_guard_accepts(self):
        request = v2.arguments(CAS.APPLY)
        old = ProductionRoute(self.old, self.group)
        before = old.cache_snapshot()
        self.assertEqual(old.request(request), 1)
        self.assertEqual(old.cache_snapshot(), before)
        self.assertEqual(old.notifications, 0)
        new = ProductionRoute(self.image, self.group)
        self.assertEqual(new.request(request), 0)
        self.assertEqual(new.notifications, 1)

    def test_exact_apply_and_restore_preserve_actual_live_padding(self):
        group = bytearray(self.group)
        for index in range(12):
            start = settings.offset(index) + 1
            group[start:start + 3] = bytes([0x92, index, 0x81])
        vm = ProductionRoute(self.image, group)
        old, validity = vm.cache_snapshot()
        offset = vm.slot - settings.CACHE
        changed = bytearray(settings.profile.channel_record())
        changed[1:4] = old[offset + 1:offset + 4]
        self.assertEqual(vm.request(v2.arguments(CAS.APPLY)), 0)
        self.assertEqual(vm.cache_snapshot(), (old[:offset] + changed + old[offset + 84:], validity))
        self.assertEqual(vm.request(v2.arguments(CAS.APPLY)), 1)
        self.assertEqual(vm.request(v2.arguments(CAS.RESTORE)), 0)
        self.assertEqual(vm.cache_snapshot(), (old, validity))
        self.assertEqual(vm.request(v2.arguments(CAS.RESTORE)), 1)
        self.assertEqual(vm.notifications, 2)

    def test_rejects_field_drift_and_invalid_padding(self):
        for index in range(12):
            for pad in (False, True):
                with self.subTest(index=index, invalid_padding=pad):
                    vm = ProductionRoute(self.image, self.group)
                    address = vm.group + settings.offset(index)
                    if pad:
                        byte, bit = divmod(address + 1 - settings.CACHE, 8)
                        vm.cpu.mem_write(settings.VALIDITY + byte, bytes([0xFF ^ (1 << bit)]))
                    else:
                        address += 4
                        vm.cpu.mem_write(address, bytes([vm.cpu.mem_read(address, 1)[0] ^ 1]))
                    before = vm.cache_snapshot()
                    self.assertEqual(vm.request(v2.arguments(CAS.APPLY)), 1)
                    self.assertEqual(vm.cache_snapshot(), before)
                    self.assertEqual(vm.notifications, 0)


isolated = v2.first.prior.prior.old.isolated('test_collector_record_trial.py', 'record_v2_existing_route_tests')
isolated.NativeRoute = ProductionRoute


class CorrectedRouteTests(isolated.RecordRouteTests):
    @classmethod
    def setUpClass(cls):
        cls.group = bytes(settings.SettingsFixture(BASE).settings)
        cls.image = v2.build(BASE, first.records(cls.group))


class CorrectedWorkerTests(first.flash.CollectorWorkerTests):
    @classmethod
    def setUpClass(cls):
        manifest = json.loads((v2.OUTPUT / 'manifest.json').read_text())['packages']
        cls.metadata, cls.restore_metadata = manifest['diagnostic'], manifest['restore']
        diagnostic, restore = v2.OUTPUT / 'diagnostic', v2.OUTPUT / 'restore'
        cls.payload = (diagnostic / cls.metadata['payload_filename']).read_bytes()
        cls.restore = (restore / cls.restore_metadata['payload_filename']).read_bytes()
        cls.before = (diagnostic / 'expected-before.bin').read_bytes()
        cls.target = (diagnostic / 'target-full.bin').read_bytes()
        assert cls.before == BASE and cls.target == v2.build(BASE, v2.prior_records())
        vm = first.flash.CollectorFlashVM(cls.payload, stop_validated=True)
        assert vm.run() == 'validated' and not vm.erases and not vm.programs
        cls.snapshot = vm.validation_snapshot


if __name__ == '__main__':
    unittest.main(verbosity=2)
