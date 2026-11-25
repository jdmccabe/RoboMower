"""Isolated native channel setup, settings-cache writes and startup load."""
import struct
import unittest

from onboard_logger import inspect_bindings as native
import prepare_collector_channel8 as profile
from unicorn import arm_const as arm


ROOT = 0xC0685BE0
STRIDE = 0xE40
GROUP, SLOT, RECORD_BYTES = profile.GROUP, profile.SLOT, profile.RECORD_BYTES
FRAME, PAYLOAD = 0x20001000, 0x20001100
SET_CONFIG, CLEAR_CHANNEL, LOAD_SETTINGS = 0x08198B08, 0x081A4502, 0x080B6E08
STORE_READ, STORE_WRITE, EVENT_POST = 0x08037FB0, 0x08037FCC, 0x080368E2
ZERO_HELPERS, COPY_PATH = (0x08020248, 0x08020268), 0x080423DC
CHECK_FILE, STAT_FILE, CHECK_SIGNATURE, LOG = 0x080B70FC, 0x08051E0C, 0x08059624, 0x0803FA7C
FILE_SCRATCH = ROOT + 0x8F1C
INTERNAL_SIGNATURE_FLAG = 0x2A4
REGS = (arm.UC_ARM_REG_R0, arm.UC_ARM_REG_R1, arm.UC_ARM_REG_R2, arm.UC_ARM_REG_R3)
GROUP_BYTES = 1016
SETTINGS_TABLE, SETTINGS_CONTEXT = 0x08038A8C, 0x20045F28
CACHE, VALIDITY = 0x20010000, 0x20030000
READBACK, REPLACEMENT = 0x20039000, 0x20039100
MUTEX, LOCK, UNLOCK, NOTIFY, COPY = 0x1234, 0x0803722E, 0x080371F8, 0x080388CC, 0x080201B4


def channel(index):
    return ROOT + 0x18 + index * STRIDE


def offset(index):
    return index * RECORD_BYTES + (4 if index < 8 else 8)


def config_payload():
    return struct.pack('<5I3B64s', SLOT, *profile.TIMING, 1, *profile.FLAGS, profile.BASE_PATH)


def record(timing, used, flags, path):
    return struct.pack('<B3x3I3B64sx', used, *timing, *flags, path)


class SettingsFixture(native.NativeFixture):
    def __init__(self, image):
        super().__init__(image)
        self.cpu.mem_map(0xC0685000, 0xA000)
        self.cpu.mem_write(ROOT, b'\1\0\1')
        self.cpu.mem_write(0x200466B7, b'\1')
        self.settings = bytearray(GROUP_BYTES)
        self.settings[:2] = b'\1\1'  # Available and enabled.
        self.settings[INTERNAL_SIGNATURE_FLAG] = 1
        for index in range(10):
            base = channel(index)
            used = int(index in (4, 5))
            flags = bytes((used, 0, 1))
            path = f'Configs/Previous{index}'.encode().ljust(64, b'\0')
            timing = (10000 + index, 4 + index, 2)
            self.cpu.mem_write(base + 0x341, bytes([used]) + flags)
            self.cpu.mem_write(base + 0x348, struct.pack('<3I', *timing))
            self.cpu.mem_write(base + 0x88, path)
            start = offset(index)
            self.settings[start:start + RECORD_BYTES] = record(timing, used, flags, path)
        # Synthetic reserved records with canaries, not a device snapshot.
        self.settings[offset(10):] = b'\x5a' * (2 * RECORD_BYTES)
        self.writes = []
        self.events = []
        self.reply = None
        self.loading = False
        self.checking_file = False
        self.stat_paths = []
        for address in (STORE_READ, STORE_WRITE, EVENT_POST, *ZERO_HELPERS, COPY_PATH):
            self.cpu.hook_add(native.UC_HOOK_CODE, self.stub, begin=address, end=address)

    def write(self, cpu, access, address, size, value, data):
        # The startup loader builds all channel contexts. The RPC handlers may
        # write only the selected channel. Settings writes are captured below.
        low, high = (channel(0), channel(10)) if self.loading else (channel(SLOT), channel(SLOT + 1))
        assert (native.STACK - 2048 <= address and address + size <= native.STACK
                or low <= address and address + size <= high
                or self.checking_file and FILE_SCRATCH <= address and address + size <= FILE_SCRATCH + 196), hex(address)

    def hook(self, cpu, address, size, data):
        if address == native.CALLBACK:
            frame, result, length, _ = [cpu.reg_read(register) for register in REGS]
            assert frame == FRAME and length == 0
            self.reply = result
            cpu.reg_write(arm.UC_ARM_REG_PC, cpu.reg_read(arm.UC_ARM_REG_LR))
        else:
            super().hook(cpu, address, size, data)

    def stub(self, cpu, address, size, data):
        first, second, third, fourth = [cpu.reg_read(register) for register in REGS]
        if address == STORE_READ:
            assert first == GROUP
            assert ((second in (0, 1, INTERNAL_SIGNATURE_FLAG) and third == 1) or
                    (self.loading and third == RECORD_BYTES and second in map(offset, range(12))))
            self.write(cpu, 0, fourth, third, 0, None)
            cpu.mem_write(fourth, bytes(self.settings[second:second + third]))
            first = 1
        elif address == STORE_WRITE:
            assert first == GROUP and third == RECORD_BYTES and second in map(offset, range(12))
            record = bytes(cpu.mem_read(fourth, third))
            self.writes.append((second, record))
            self.settings[second:second + third] = record
            first = 1
        elif address == EVENT_POST:
            assert (first, second) in ((0, SLOT), (9, SLOT))
            self.events.append((first, second, third))
            first = 1
        elif address == COPY_PATH:
            assert third == 64
            self.write(cpu, 0, first, third, 0, None)
            value = bytes(cpu.mem_read(second, third)).split(b'\0', 1)[0]
            cpu.mem_write(first, value.ljust(third, b'\0'))
        else:
            assert address in ZERO_HELPERS and 0 < second <= STRIDE
            self.write(cpu, 0, first, second, 0, None)
            cpu.mem_write(first, bytes(second))
        cpu.reg_write(arm.UC_ARM_REG_R0, first)
        cpu.reg_write(arm.UC_ARM_REG_PC, cpu.reg_read(arm.UC_ARM_REG_LR))

    def rpc(self, handler, payload):
        self.done = False
        self.reply = None
        self.cpu.mem_write(FRAME, struct.pack('<IHHHHI', 1, 0, 0, 0, len(payload), PAYLOAD))
        self.cpu.mem_write(PAYLOAD, payload)
        self.call(handler, FRAME, native.CALLBACK | 1)
        assert self.reply is not None
        return self.reply

    def load_channels(self, settings):
        self.settings[:] = settings
        self.loading = True
        self.done = False
        try:
            self.call(LOAD_SETTINGS)
        finally:
            self.loading = False
        assert not self.writes and not self.events
        return [bytes(self.cpu.mem_read(channel(index), STRIDE)) for index in range(10)]

    def check_command_file(self, contents):
        def files(cpu, address, size, data):
            first, second, third, _ = [cpu.reg_read(register) for register in REGS]
            assert address != CHECK_SIGNATURE, 'The non-internal channel must use the native file-stat branch'
            if address == STAT_FILE:
                assert first == 0 and second == FILE_SCRATCH
                filename = bytes(cpu.mem_read(second, 196)).split(b'\0', 1)[0].decode('ascii')
                assert filename == profile.COMMAND_PATH
                self.stat_paths.append(filename)
                self.write(cpu, 0, third, 4, 0, None)
                cpu.mem_write(third, struct.pack('<I', len(contents) if contents is not None else 0))
                cpu.reg_write(arm.UC_ARM_REG_R0, int(contents is not None))
            else:
                assert address == LOG and first == 2 and third == 0x697  # Expected file-missing message.
            cpu.reg_write(arm.UC_ARM_REG_PC, cpu.reg_read(arm.UC_ARM_REG_LR))

        hooks = [self.cpu.hook_add(native.UC_HOOK_CODE, files, begin=address, end=address)
                 for address in (STAT_FILE, CHECK_SIGNATURE, LOG)]
        self.checking_file = True
        self.done = False
        try:
            return self.call(CHECK_FILE, channel(SLOT))
        finally:
            self.checking_file = False
            for hook in hooks:
                self.cpu.hook_del(hook)


class RecordFixture(native.NativeFixture):
    """Run the original byte and validity logic with mutex/flush stubs."""

    def __init__(self, image, settings):
        super().__init__(image)
        table = [struct.unpack_from('<II', image, SETTINGS_TABLE - native.BASE + index * 8)
                 for index in range(96)]
        group_index = table.index((GROUP, GROUP_BYTES))
        self.group = CACHE + sum(size for _, size in table[:group_index])
        self.total = sum(size for _, size in table)
        self.validity_bytes = (self.total + 7) // 8
        self.slot = self.group + offset(SLOT)
        self.cpu.mem_write(CACHE, b'\xa5' * self.total)
        self.cpu.mem_write(self.group, bytes(settings))
        self.cpu.mem_write(VALIDITY, b'\xff' * self.validity_bytes)
        self.cpu.mem_write(SETTINGS_CONTEXT, struct.pack('<III', CACHE, VALIDITY, self.total))
        self.cpu.mem_write(SETTINGS_CONTEXT + 0x20, struct.pack('<I', MUTEX))
        self.cpu.mem_write(SETTINGS_CONTEXT + 0x26, b'\1')
        self.locked = False
        self.notifications = 0
        for address in (LOCK, UNLOCK, NOTIFY, COPY):
            self.cpu.hook_add(native.UC_HOOK_CODE, self.stub, begin=address, end=address)

    def write(self, cpu, access, address, size, value, data):
        validity_start = VALIDITY + (self.slot - CACHE) // 8
        validity_end = VALIDITY + (self.slot - CACHE + RECORD_BYTES + 7) // 8
        assert (native.STACK - 2048 <= address and address + size <= native.STACK
                or self.slot <= address and address + size <= self.slot + RECORD_BYTES
                or validity_start <= address and address + size <= validity_end
                or READBACK <= address and address + size <= READBACK + RECORD_BYTES), hex(address)

    def stub(self, cpu, address, size, data):
        first, second, third, _ = [cpu.reg_read(register) for register in REGS]
        if address == LOCK:
            assert first == MUTEX and second == 0xFFFFFFFF and not self.locked
            self.locked = True
        elif address == UNLOCK:
            assert first == MUTEX and self.locked
            self.locked = False
        elif address == NOTIFY:
            assert self.locked
            self.notifications += 1
        else:
            assert address == COPY and self.locked
            assert (first, second, third) == (READBACK, self.slot, RECORD_BYTES)
            cpu.mem_write(first, bytes(cpu.mem_read(second, third)))
        cpu.reg_write(arm.UC_ARM_REG_PC, cpu.reg_read(arm.UC_ARM_REG_LR))

    def read_record(self):
        self.done = False
        success = self.call(STORE_READ, GROUP, offset(SLOT), RECORD_BYTES, READBACK)
        assert not self.locked
        return bytes(self.cpu.mem_read(READBACK, RECORD_BYTES)) if success == 1 else None

    def write_record(self, value):
        assert len(value) == RECORD_BYTES
        self.done = False
        self.cpu.mem_write(REPLACEMENT, value)
        result = self.call(STORE_WRITE, GROUP, offset(SLOT), RECORD_BYTES, REPLACEMENT)
        assert not self.locked and result == 1

    def cache_snapshot(self):
        return (bytes(self.cpu.mem_read(CACHE, self.total)),
                bytes(self.cpu.mem_read(VALIDITY, self.validity_bytes)))


class ChannelSettings(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.image, _ = native.load()

    def test_stock_set_and_clear_submit_all_records_and_leave_stale_slot(self):
        fixture = SettingsFixture(self.image)
        before = bytes(fixture.settings)
        self.assertEqual(fixture.rpc(SET_CONFIG, config_payload()), 0)
        self.assertEqual(fixture.settings[offset(SLOT)], 1)
        self.assertEqual(fixture.rpc(CLEAR_CHANNEL, struct.pack('<I', SLOT)), 0)
        self.assertEqual([event[:2] for event in fixture.events], [(0, SLOT), (9, SLOT)])
        self.assertEqual([position for position, _ in fixture.writes], list(map(offset, range(12))) * 2)
        changed = [index for index in range(12)
                   if fixture.settings[offset(index):offset(index) + RECORD_BYTES]
                   != before[offset(index):offset(index) + RECORD_BYTES]]
        self.assertEqual(changed, [8, 10, 11])
        self.assertEqual(fixture.settings[offset(SLOT)], 0)
        self.assertIn(profile.BASE_PATH, fixture.settings[offset(SLOT):offset(SLOT) + RECORD_BYTES])

    def test_single_record_write_load_and_exact_rollback_preserve_other_bytes(self):
        baseline = SettingsFixture(self.image)
        original_settings = bytes(baseline.settings)
        base_channels = baseline.load_channels(original_settings)
        store = RecordFixture(self.image, original_settings)
        before_cache, before_validity = store.cache_snapshot()
        prior = store.read_record()
        self.assertEqual(prior, original_settings[offset(SLOT):offset(SLOT) + RECORD_BYTES])
        self.assertEqual(offset(SLOT), profile.OFFSET)
        temporary = profile.channel_record()
        store.write_record(temporary)
        self.assertEqual(store.read_record(), temporary)
        cache, validity = store.cache_snapshot()
        start = store.slot - CACHE
        self.assertEqual(cache, before_cache[:start] + temporary + before_cache[start + RECORD_BYTES:])
        self.assertEqual(validity, before_validity)
        loaded = SettingsFixture(self.image).load_channels(cache[store.group - CACHE:store.group - CACHE + GROUP_BYTES])
        self.assertEqual(loaded[:SLOT] + loaded[SLOT + 1:], base_channels[:SLOT] + base_channels[SLOT + 1:])
        self.assertEqual(loaded[SLOT][0x341:0x345], b'\1\1\0\0')
        self.assertEqual(loaded[SLOT][0x348:0x354], struct.pack('<3I', *profile.TIMING))
        self.assertEqual(loaded[SLOT][0x88:0xC8], profile.BASE_PATH.ljust(64, b'\0'))
        store.write_record(prior)
        self.assertEqual(store.read_record(), prior)
        restored_cache, restored_validity = store.cache_snapshot()
        self.assertEqual((restored_cache, restored_validity), (before_cache, before_validity))
        self.assertEqual(store.notifications, 2)
        restored = SettingsFixture(self.image).load_channels(
            restored_cache[store.group - CACHE:store.group - CACHE + GROUP_BYTES])
        self.assertEqual(restored, base_channels)

    def test_invalid_prior_byte_refuses_snapshot(self):
        settings = SettingsFixture(self.image).settings
        store = RecordFixture(self.image, settings)
        index = store.slot - CACHE
        store.cpu.mem_write(VALIDITY + index // 8, bytes([0xFF ^ (1 << (index % 8))]))
        before = store.cache_snapshot()
        self.assertIsNone(store.read_record())
        self.assertEqual(store.cache_snapshot(), before)
        self.assertEqual(store.notifications, 0)

    def test_fixed_profile_resolves_command_file_and_refuses_missing_file(self):
        fixture = SettingsFixture(self.image)
        settings = fixture.settings[:]
        settings[profile.OFFSET:profile.OFFSET + RECORD_BYTES] = profile.channel_record()
        fixture.load_channels(settings)
        config = profile.build_config()
        self.assertEqual(fixture.check_command_file(config), 0)
        self.assertEqual(fixture.check_command_file(None), 3)
        self.assertEqual(fixture.check_command_file(b''), 3)
        self.assertEqual(fixture.stat_paths, [profile.COMMAND_PATH] * 3)
        self.assertEqual(fixture.settings[INTERNAL_SIGNATURE_FLAG], 1)
        self.assertEqual(bytes(fixture.settings), bytes(settings))
        self.assertFalse(fixture.writes or fixture.events)


if __name__ == '__main__':
    unittest.main(verbosity=2)
