"""Native qualification of the recovery-only writer and exact active preimage."""
import json
import unittest

import prepare_collector_record_recovery as patch
import test_collector_record_trial as route
import test_collector_record_v2 as layout
from test_collector_diagnostics import BASE, PolicyVM
from test_wifi_transport_patch import boot_validator


cas, native, settings = patch.cas, route.native, route.settings


class RecordRecoveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        group = bytes(settings.SettingsFixture(BASE).settings)
        records = route.records(group)
        cls.old = patch.second.build(BASE, records)
        cls.image = patch.build(BASE, records)
        cls.original = group
        active = bytearray(group)
        offset = settings.offset(cas.profile.SLOT)
        active[offset:offset + 84] = cas.profile.channel_record()
        for index in range(12):
            start = settings.offset(index)
            for pad in patch.PADDING:
                active[start + pad] = (0x40 + index + pad) & 0xFF
        cls.active = bytes(active)

    def test_service_can_only_request_the_exact_rollback(self):
        old, vm = PolicyVM(self.old), PolicyVM(self.image)
        rollback, apply = patch.arguments(cas.RESTORE), patch.arguments(cas.APPLY)
        self.assertEqual(vm.run(patch.OP, payload=rollback), 0)
        self.assertEqual(old.run(patch.OP, payload=apply), 0)
        self.assertEqual(vm.run(patch.OP, payload=apply), 5)
        for length in (0, 4, 7, 9, 52):
            self.assertEqual(vm.run(patch.OP, payload=rollback, declared=length), 5)
        for level in (0, 1, 3, 4, 5):
            self.assertEqual(vm.run(patch.OP, level=level, payload=rollback), old.run(patch.OP, level=level, payload=rollback))

    def test_exact_active_fields_restore_and_preserve_all_padding(self):
        vm = layout.ProductionRoute(self.image, self.active)
        before, bitmap = vm.cache_snapshot()
        offset = vm.slot - settings.CACHE
        expected = bytearray(route.records(self.original)[8])
        for pad in patch.PADDING:
            expected[pad] = self.active[settings.offset(8) + pad]
        self.assertEqual(vm.request(patch.arguments(cas.RESTORE), overrides={patch.second.first.CHANNEL_USED: 1}), 0)
        self.assertEqual(vm.cache_snapshot(), (before[:offset] + expected + before[offset + 84:], bitmap))
        self.assertEqual(vm.notifications, 1)

    def test_reproduces_previous_rollback_refusal_for_the_trailing_byte(self):
        old = layout.ProductionRoute(self.old, self.active)
        before = old.cache_snapshot()
        self.assertEqual(old.request(patch.arguments(cas.RESTORE)), 1)
        self.assertEqual(old.cache_snapshot(), before)
        self.assertEqual(old.notifications, 0)

    def test_refuses_replay_and_never_enables_apply(self):
        vm = layout.ProductionRoute(self.image, self.active)
        self.assertEqual(vm.request(patch.arguments(cas.RESTORE)), 0)
        original = vm.cache_snapshot()
        self.assertEqual(vm.request(patch.arguments(cas.RESTORE)), 1)
        self.assertEqual(vm.request(patch.arguments(cas.APPLY)), 1)
        self.assertEqual(vm.cache_snapshot(), original)
        self.assertEqual(vm.notifications, 1)

    def test_rejects_unrelated_field_or_invalid_padding(self):
        for index in range(12):
            for invalid_pad in (False, True):
                with self.subTest(index=index, invalid_pad=invalid_pad):
                    vm = layout.ProductionRoute(self.image, self.active)
                    address = vm.group + settings.offset(index)
                    if invalid_pad:
                        byte, bit = divmod(address + 83 - settings.CACHE, 8)
                        vm.cpu.mem_write(settings.VALIDITY + byte, bytes([0xFF ^ (1 << bit)]))
                    else:
                        address += 4
                        vm.cpu.mem_write(address, bytes([vm.cpu.mem_read(address, 1)[0] ^ 1]))
                    before = vm.cache_snapshot()
                    self.assertEqual(vm.request(patch.arguments(cas.RESTORE)), 1)
                    self.assertEqual(vm.cache_snapshot(), before)
                    self.assertEqual(vm.notifications, 0)

    def test_requires_stationary_awake_idle_non_internal_channel(self):
        route_patch = patch.second.first
        vm = layout.ProductionRoute(self.image, self.active)
        before = vm.cache_snapshot()
        payload = patch.arguments(cas.RESTORE)
        for function, value in ((route_patch.STATE, 5), (route_patch.POWER, 0), (route_patch.ERROR, 1),
                                (route_patch.DRIVER_OWNER, 1), (route_patch.CHANNEL_STATE, 6),
                                (route_patch.CHANNEL_INTERNAL, 1)):
            self.assertEqual(vm.request(payload, overrides={function: value}), 1)
        self.assertEqual(vm.cache_snapshot(), before)
        self.assertEqual(vm.acquisitions, 0)

    def test_stock_advanced_handler_is_preserved(self):
        old, vm = (layout.ProductionRoute(image, self.active) for image in (self.old, self.image))
        self.assertEqual(vm.request(bytes(8), level=3), old.request(bytes(8), level=3))
        self.assertEqual(vm.legacy_calls, 1)
        self.assertEqual(vm.acquisitions, 0)

    def test_compiled_loader_and_saver_identify_trailing_padding(self):
        first = settings.SettingsFixture(BASE)
        group = bytes(first.settings)
        changed = bytearray(group)
        for index in range(10):
            changed[settings.offset(index) + 83] ^= 0x55
        self.assertEqual(first.load_channels(group), settings.SettingsFixture(BASE).load_channels(changed))
        submissions = []
        for tail in (0x19, 0x37):
            vm = settings.SettingsFixture(BASE)
            vm.cpu.mem_write(native.STACK - 0x70 + 83, bytes([tail]))
            vm.call(0x080B6EEC)
            submissions.append([record for _, record in vm.writes])
        for before, after in zip(submissions[0][:10], submissions[1][:10]):
            self.assertEqual([i for i, (a, b) in enumerate(zip(before, after)) if a != b], [83])
        self.assertEqual(submissions[0][10:], submissions[1][10:])


class ActiveRecoveryWorkerTests(route.flash.CollectorWorkerTests):
    @classmethod
    def setUpClass(cls):
        manifest = json.loads((patch.OUTPUT / 'manifest.json').read_text())['packages']
        cls.metadata, cls.restore_metadata = manifest['diagnostic'], manifest['restore']
        diagnostic, restore = patch.OUTPUT / 'diagnostic', patch.OUTPUT / 'restore'
        cls.payload = (diagnostic / cls.metadata['payload_filename']).read_bytes()
        cls.restore = (restore / cls.restore_metadata['payload_filename']).read_bytes()
        cls.before = (diagnostic / 'expected-before.bin').read_bytes()
        cls.target = (diagnostic / 'target-full.bin').read_bytes()
        assert patch.original.digest(cls.before) == patch.SOURCE_SHA
        assert cls.target == patch.build(BASE, patch.prior_records())
        vm = route.flash.CollectorFlashVM(cls.payload, cls.before, stop_validated=True)
        assert vm.run() == 'validated' and not vm.erases and not vm.programs
        cls.snapshot = vm.validation_snapshot

    def test_fixed_layout_boot_validation_and_distinct_new_geometry(self):
        self.assertEqual(len(self.payload), 266240)
        self.assertEqual(len(self.restore), 266240)
        self.assertEqual(boot_validator(self.before), 1)
        self.assertEqual(boot_validator(self.target), 1)
        self.assertEqual(boot_validator(BASE), 1)
        self.assertEqual([x['sector'] for x in self.metadata['sectors']], [5, 23])
        self.assertEqual(self.payload[0x1000:], self.target[0x20000:0x40000] + self.target[0x1E0000:])
        self.assertEqual(self.restore[0x1000:], BASE[0x20000:0x40000] + BASE[0x1E0000:])

    def test_programs_only_sector5_and23_footer_last_then_exact_reset(self):
        vm = route.flash.CollectorFlashVM(self.payload, self.before)
        self.assertEqual(vm.continue_snapshot(self.snapshot), 'reset')
        self.assertEqual(vm.erases, [0x1E0000])
        self.assertEqual(bytes(vm.cpu.mem_read(route.flash.FLASH, 0x200000)), self.target)
        self.assertEqual(vm.flag(), 0xB6B6)
