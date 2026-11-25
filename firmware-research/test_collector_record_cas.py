"""Execute the scoped native cache update and exact rollback in isolation."""
import unittest

import prepare_collector_record_cas as cas
import test_collector_channel_settings as settings
from unicorn import arm_const as arm


native = settings.native
SAVED = tuple(getattr(arm, f'UC_ARM_REG_R{number}') for number in range(4, 12))
CANARIES = tuple(range(0x741000, 0x741008))


def records(group):
    return [group[offset:offset + settings.RECORD_BYTES]
            for offset in map(settings.offset, range(cas.RECORDS))]


class GuardedStore(settings.RecordFixture):
    def __init__(self, image, current):
        super().__init__(image, current)
        self.acquire_allowed = True
        self.drift_on_acquire = None
        self.acquisitions = 0
        self.releases = 0
        self.cpu.hook_add(native.UC_HOOK_CODE, self.require_locked, begin=cas.IS_VALID, end=cas.IS_VALID)

    def require_locked(self, cpu, address, size, data):
        assert self.locked, 'Preimage validity checked without the native mutex'

    def stub(self, cpu, address, size, data):
        if address != settings.LOCK:
            if address == settings.UNLOCK:
                self.releases += 1
            return super().stub(cpu, address, size, data)
        first, wait = (cpu.reg_read(register) for register in settings.REGS[:2])
        assert first == settings.MUTEX and wait == 0 and not self.locked
        self.acquisitions += 1
        if self.drift_on_acquire is not None:
            address = self.drift_on_acquire
            cpu.mem_write(address, bytes([cpu.mem_read(address, 1)[0] ^ 1]))
        self.locked = self.acquire_allowed
        cpu.reg_write(arm.UC_ARM_REG_R0, int(self.locked))
        cpu.reg_write(arm.UC_ARM_REG_PC, cpu.reg_read(arm.UC_ARM_REG_LR))

    def change(self, direction):
        cpu = self.cpu
        self.done = False
        for register, value in zip(SAVED, CANARIES):
            cpu.reg_write(register, value)
        cpu.reg_write(arm.UC_ARM_REG_R0, direction)
        cpu.reg_write(arm.UC_ARM_REG_SP, native.STACK)
        cpu.reg_write(arm.UC_ARM_REG_LR, native.RETURN | 1)
        cpu.emu_start(cas.ENTRY | 1, native.RETURN + 8, count=150000)
        assert self.done and not self.locked and cpu.reg_read(arm.UC_ARM_REG_SP) == native.STACK
        assert tuple(cpu.reg_read(register) for register in SAVED) == CANARIES
        return cpu.reg_read(arm.UC_ARM_REG_R0)


class ChannelRecordCAS(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        image, _ = native.load()
        cls.group = bytes(settings.SettingsFixture(image).settings)
        code, data = cas.compile_helper(image, records(cls.group))
        fixture = bytearray(image)
        for address, content in ((cas.ENTRY, code), (cas.DATA, data)):
            start = address - native.BASE
            fixture[start:start + len(content)] = content
        cls.image = bytes(fixture)

    def test_exact_apply_and_rollback_use_native_writer_and_refuse_replay(self):
        vm = GuardedStore(self.image, self.group)
        before, validity = vm.cache_snapshot()
        offset = vm.slot - settings.CACHE
        self.assertEqual(vm.change(cas.RESTORE), 0)
        self.assertEqual(vm.change(cas.APPLY), 1)
        expected = before[:offset] + settings.profile.channel_record() + before[offset + settings.RECORD_BYTES:]
        self.assertEqual(vm.cache_snapshot(), (expected, validity))
        self.assertEqual(vm.change(cas.APPLY), 0)
        self.assertEqual(vm.cache_snapshot(), (expected, validity))
        self.assertEqual(vm.change(cas.RESTORE), 1)
        self.assertEqual(vm.cache_snapshot(), (before, validity))
        self.assertEqual(vm.change(cas.RESTORE), 0)
        self.assertEqual(vm.cache_snapshot(), (before, validity))
        self.assertEqual((vm.acquisitions, vm.releases, vm.notifications), (5, 5, 2))

    def test_changed_or_invalid_bytes_in_every_record_refuse(self):
        for index in range(cas.RECORDS):
            for invalidate in (False, True):
                with self.subTest(index=index, invalidate=invalidate):
                    vm = GuardedStore(self.image, self.group)
                    address = vm.group + settings.offset(index) + settings.RECORD_BYTES - 1
                    if invalidate:
                        byte, bit = divmod(address - settings.CACHE, 8)
                        vm.cpu.mem_write(settings.VALIDITY + byte, bytes([0xFF ^ (1 << bit)]))
                    else:
                        vm.cpu.mem_write(address, bytes([vm.cpu.mem_read(address, 1)[0] ^ 1]))
                    before = vm.cache_snapshot()
                    self.assertEqual(vm.change(cas.APPLY), 0)
                    self.assertEqual(vm.cache_snapshot(), before)
                    self.assertEqual((vm.acquisitions, vm.releases, vm.notifications), (1, 1, 0))

    def test_preimage_is_checked_after_acquiring_mutex(self):
        vm = GuardedStore(self.image, self.group)
        vm.drift_on_acquire = vm.group + settings.offset(10)
        before, validity = vm.cache_snapshot()
        offset = vm.drift_on_acquire - settings.CACHE
        self.assertEqual(vm.change(cas.APPLY), 0)
        self.assertEqual(vm.cache_snapshot(), (before[:offset] + bytes([before[offset] ^ 1]) + before[offset + 1:], validity))
        self.assertEqual((vm.acquisitions, vm.releases, vm.notifications), (1, 1, 0))

    def test_busy_mutex_or_uninitialized_store_fails_closed(self):
        vm = GuardedStore(self.image, self.group)
        before = vm.cache_snapshot()
        vm.acquire_allowed = False
        self.assertEqual(vm.change(cas.APPLY), 0)
        vm.cpu.mem_write(cas.CONTEXT + 0x26, b'\0')
        self.assertEqual(vm.change(cas.APPLY), 0)
        self.assertEqual(vm.change(0xFFFFFFFF), 0)
        self.assertEqual(vm.cache_snapshot(), before)
        self.assertEqual((vm.acquisitions, vm.releases, vm.notifications), (1, 0, 0))


if __name__ == '__main__':
    unittest.main(verbosity=2)
