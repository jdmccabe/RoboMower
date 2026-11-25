"""Exercise the new admission code, original reader and exact worker pair."""
import struct
import unittest

import prepare_collector_settings_snapshot as snapshot
import test_collector_channel_settings as settings
import test_collector_read_workers as flash
from test_collector_diagnostics import BASE, INPUT, PolicyVM
from unicorn import arm_const as arm


class SnapshotPolicy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.image = snapshot.build(BASE)

    def test_settings_all_offsets_and_sizes_are_bounded_to_the_fixed_slices(self):
        vm = PolicyVM(self.image)
        for width in (4, 40):
            for offset in range(settings.GROUP_BYTES + 1):
                payload = struct.pack('<III', snapshot.GROUP, offset, width)
                expected = 0 if payload in snapshot.READ_ARGUMENTS else 5
                self.assertEqual(vm.run(snapshot.SETTINGS_READ, payload=payload), expected, (offset, width))
        for group, offset, width in ((0x291, 680, 40), (0x293, 680, 40), (0x292, 680, 84),
                                     (0x292, 680, 0), (0x292, 0xFFFFFFFF, 4), (0x292, 680, 0xFFFFFFFF)):
            payload = struct.pack('<III', group, offset, width)
            self.assertEqual(vm.run(snapshot.SETTINGS_READ, payload=payload), 5)

    def test_native_baseline_refuses_and_new_read_requires_service(self):
        payload = struct.pack('<III', snapshot.GROUP, snapshot.record_offset(8), 40)
        vm = PolicyVM(self.image)
        self.assertEqual(PolicyVM(BASE).run(snapshot.SETTINGS_READ, payload=payload), 5)
        for level in (0, 1, 4, 5):
            self.assertEqual(vm.run(snapshot.SETTINGS_READ, level=level, payload=payload), 5)
            self.assertEqual(vm.run(snapshot.HEAP_READ, level=level), 5)
        for length, pointer in ((11, INPUT), (13, INPUT), (12, 0)):
            self.assertEqual(vm.run(snapshot.SETTINGS_READ, payload=payload, declared=length, input_pointer=pointer), 5)
        self.assertEqual(vm.run(snapshot.HEAP_READ), 0)
        self.assertEqual(vm.run(snapshot.HEAP_READ, payload=b'\0'), 5)

    def test_prior_grants_and_native_write_refusals_are_preserved(self):
        prior = PolicyVM(snapshot.original.build(BASE))
        vm = PolicyVM(self.image)
        start = snapshot.original.ACCESS_TABLE - snapshot.original.FLASH
        table = BASE[start:start + snapshot.original.ACCESS_COUNT * 8]
        for major, minor, _ in struct.iter_unpack('<HHI', table):
            for level in range(6):
                self.assertEqual(vm.run((major, minor), level=level), prior.run((major, minor), level=level))
        for major, minors in ((4804, range(10)), (4512, range(12)), (5412, range(22)), (5612, range(10))):
            for minor in minors:
                operation = (major, minor)
                if operation == snapshot.HEAP_READ:
                    continue
                for payload in (b'', struct.pack('<I', 8), struct.pack('<I', 9), bytes(52), bytes(96)):
                    self.assertEqual(vm.run(operation, payload=payload), prior.run(operation, payload=payload))


class NativeReader(settings.RecordFixture):
    def __init__(self, image, records):
        super().__init__(image, records)
        self.cpu.hook_add(settings.native.UC_HOOK_CODE, self.stub, begin=0x08020268, end=0x08020268)

    def stub(self, cpu, address, size, data):
        dest, source, length, _ = [cpu.reg_read(register) for register in settings.REGS]
        if address == 0x08020268:
            assert source == 40
            self.write(cpu, 0, dest, source, 0, None)
            cpu.mem_write(dest, bytes(source))
        elif address == settings.COPY:
            assert self.locked and (source - self.group, length) == self.chunk
            self.write(cpu, 0, dest, length, 0, None)
            cpu.mem_write(dest, bytes(cpu.mem_read(source, length)))
        else:
            return super().stub(cpu, address, size, data)
        cpu.reg_write(arm.UC_ARM_REG_PC, cpu.reg_read(arm.UC_ARM_REG_LR))

    def hook(self, cpu, address, size, data):
        if address != settings.native.CALLBACK:
            return super().hook(cpu, address, size, data)
        frame, result, length, pointer = [cpu.reg_read(register) for register in settings.REGS]
        assert frame == settings.FRAME and (result, length) in ((0, 40), (1, 0))
        self.reply = result, bytes(cpu.mem_read(pointer, length)) if length else b''
        cpu.reg_write(arm.UC_ARM_REG_PC, cpu.reg_read(arm.UC_ARM_REG_LR))

    def request(self, offset, width):
        self.done, self.reply, self.chunk = False, None, (offset, width)
        self.cpu.mem_write(settings.FRAME, struct.pack('<IHHHHI', 1, *snapshot.SETTINGS_READ, 0, 12, settings.PAYLOAD))
        self.cpu.mem_write(settings.PAYLOAD, struct.pack('<III', snapshot.GROUP, offset, width))
        self.call(0x081A3F6C, settings.FRAME, settings.native.CALLBACK | 1)
        assert not self.locked and self.reply is not None
        return self.reply


class SettingsWrapper(unittest.TestCase):
    def test_native_wrapper_pads_short_slice_and_keeps_every_record_byte(self):
        records = settings.SettingsFixture(BASE).settings
        vm = NativeReader(BASE, records)
        original = vm.cache_snapshot()
        for slices in snapshot.RECORD_CHUNKS:
            for offset, width in slices:
                self.assertEqual(vm.request(offset, width), (0, records[offset:offset + width] + bytes(40 - width)))
        self.assertEqual(vm.cache_snapshot(), original)
        self.assertEqual(vm.notifications, 0)

    def test_native_wrapper_reports_invalid_bytes_without_returning_padded_data(self):
        records = settings.SettingsFixture(BASE).settings
        vm = NativeReader(BASE, records)
        start = snapshot.record_offset(8)
        position = vm.group + start - settings.CACHE
        vm.cpu.mem_write(settings.VALIDITY + position // 8, bytes([0xFF ^ (1 << (position % 8))]))
        self.assertEqual(vm.request(start, 40), (1, b''))
        self.assertEqual(vm.notifications, 0)


class SnapshotFlashTests(flash.CollectorWorkerTests):
    @classmethod
    def setUpClass(cls):
        cls.payload, cls.metadata, cls.before, cls.target = snapshot.package('diagnostic')
        cls.restore, cls.restore_metadata, _, _ = snapshot.package('restore')
        vm = flash.CollectorFlashVM(cls.payload, stop_validated=True)
        assert vm.run() == 'validated' and not vm.erases and not vm.programs
        cls.snapshot = vm.validation_snapshot


if __name__ == '__main__':
    unittest.main(verbosity=2)
