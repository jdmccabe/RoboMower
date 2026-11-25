"""Native routing, wire scope, bounded events and one-shot cleanup; no mower."""
import asyncio
import struct
import types
import unittest
from unittest.mock import AsyncMock, patch

import capture_protocol_logging as host
from ble_status import frame
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS, UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn import arm_const as arm


class NativeRouting(unittest.TestCase):
    def fixture(self, initialized=True):
        cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
        cpu.ctl_set_cpu_model(arm.UC_CPU_ARM_CORTEX_M4)
        cpu.mem_map(0x08000000, 0x200000)
        cpu.mem_write(0x08000000, host.audit())
        cpu.mem_map(0x20000000, 0x50000)
        cpu.mem_map(0xC06AE000, 0x6000)
        base = 0xC06AEB60
        cpu.mem_write(base, bytes([initialized]))
        cpu.mem_write(base+4, struct.pack('<II', 0xABCDEF01, 0x87654321))
        calls = []

        def stub(c, address, _size, _user):
            if address not in (0x0804FEA8, 0x08058148, 0x0803A54C, 0x0803A73E, 0x0803FA7C):
                return
            calls.append(address)
            if address == 0x0803A73E:
                self.assertEqual(c.reg_read(arm.UC_ARM_REG_R0), 0x1234567)
                self.assertEqual(c.reg_read(arm.UC_ARM_REG_R1), base+13)
                c.mem_write(base+13, b'\1')  # Synthetic link-format helper.
            c.reg_write(arm.UC_ARM_REG_R0, 0)  # Synthetic queue/link/printf helpers.
            c.reg_write(arm.UC_ARM_REG_PC, c.reg_read(arm.UC_ARM_REG_LR))

        def write(_c, _access, address, size, _value, _data):
            allowed = {(base+8, 4), (base+0x504C, 4), (base+0x5054, 1)}
            self.assertTrue((address, size) in allowed or 0x2004EFE0 <= address and address+size <= 0x2004F000,
                            (hex(address), size))

        cpu.hook_add(UC_HOOK_CODE, stub)
        cpu.hook_add(UC_HOOK_MEM_WRITE, write)
        return cpu, base, calls

    def call(self, cpu, enabled):
        for register, value in ((arm.UC_ARM_REG_R0, int(enabled)), (arm.UC_ARM_REG_R1, 0x1234567),
                                (arm.UC_ARM_REG_SP, 0x2004F000), (arm.UC_ARM_REG_LR, 0x081FF101)):
            cpu.reg_write(register, value)
        cpu.emu_start(0x08055AC7, 0x081FF100, count=10000)
        self.assertEqual(cpu.reg_read(arm.UC_ARM_REG_PC), 0x081FF100)
        self.assertEqual(cpu.reg_read(arm.UC_ARM_REG_SP), 0x2004F000)

    def test_native_external_route_changes_and_disables_without_changing_internal_route(self):
        cpu, base, calls = self.fixture()
        self.call(cpu, True)
        self.assertEqual(struct.unpack('<II', bytes(cpu.mem_read(base+4, 8))), (0xABCDEF01, 0x1234567))
        self.call(cpu, False)
        self.assertEqual(struct.unpack('<II', bytes(cpu.mem_read(base+4, 8))), (0xABCDEF01, 0))
        self.assertEqual(calls.count(0x0803FA7C), 1)

    def test_uninitialized_logging_is_a_noop_not_a_claim_of_capture(self):
        cpu, base, calls = self.fixture(initialized=False)
        self.call(cpu, True)
        self.assertEqual(struct.unpack('<II', bytes(cpu.mem_read(base+4, 8))), (0xABCDEF01, 0x87654321))
        self.assertEqual(calls, [])


class ScopeAndEvents(unittest.TestCase):
    def test_fixed_boolean_pair_and_other_control_commands_are_fenced(self):
        session = host.StreamSession(None)
        packet = lambda value: frame(1, b'\0\xaf'+struct.pack('<HHH', *host.CONTROL, len(value))+value)
        with self.assertRaisesRegex(RuntimeError, 'before owned enable'):
            session.prepare_request(packet(b'\0'))
        for op in ((4550, 1), (4550, 4), (4664, 10), (4842, 1), (4562, 0), (5296, 4), (4826, 5)):
            with self.subTest(op=op), self.assertRaises(RuntimeError):
                session.prepare_request(frame(1, b'\0\xaf'+struct.pack('<HHH', *op, 0)))
        session.prepare_request(packet(b'\1'))
        with self.assertRaisesRegex(RuntimeError, 'each permitted once'):
            session.prepare_request(packet(b'\1'))
        session.prepare_request(packet(b'\0'))
        with self.assertRaisesRegex(RuntimeError, 'each permitted once'):
            session.prepare_request(packet(b'\0'))

    def test_exact_log_event_format_and_channel_are_required(self):
        event = frame(123, b'\2'+struct.pack('<HHH', 4550, 0, 6)+b'hello\0')
        self.assertEqual(host.log_event(event, 123), 'hello')
        self.assertIsNone(host.log_event(event, 124))
        with self.assertRaises(RuntimeError):
            host.log_event(event[:-2]+b'\0\3', 123)
        with self.assertRaisesRegex(RuntimeError, 'terminated native log'):
            host.log_event(frame(123, b'\2'+struct.pack('<HHH', 4550, 0, 5)+b'hello'), 123)

    def test_tap_is_bounded_without_throwing_in_the_notification_callback(self):
        owner = types.SimpleNamespace(recording=True, packets=[], byte_count=0, overflow=False)
        queue = host.TapQueue(owner)
        with patch.object(host, 'MAX_BYTES', 6):
            queue.put_nowait(b'abc')
            queue.put_nowait(b'def')
            queue.put_nowait(b'ghi')
        self.assertEqual(owner.byte_count, 6)
        self.assertEqual(len(owner.packets), 2)
        self.assertTrue(owner.overflow)

    def test_default_never_contacts_the_mower(self):
        with patch.object(host.read, 'BleakClient', side_effect=AssertionError('Native I/O')):
            self.assertEqual(host.main([]), 0)


class Cleanup(unittest.IsolatedAsyncioTestCase):
    async def test_lost_enable_or_disable_reply_is_not_replayed(self):
        for lost in (True, False):
            calls, record = [], {}

            async def control(value):
                calls.append(value)
                if value is lost:
                    raise TimeoutError()

            session = types.SimpleNamespace(control=control, recording=False, overflow=False, byte_count=0, packets=[])
            with patch.object(host.asyncio, 'sleep', AsyncMock()):
                with self.assertRaises(TimeoutError):
                    await host.paired_capture(session, record, lambda: None)
            self.assertEqual(calls, [True, False])
            self.assertTrue(record['disable_claimed'])
            self.assertEqual(record.get('disable_acknowledged', False), lost is True)
            self.assertFalse(session.recording)

    async def test_cancellation_still_disables_once(self):
        calls, record = [], {}

        async def control(value):
            calls.append(value)

        session = types.SimpleNamespace(control=control, recording=False, overflow=False, byte_count=0, packets=[])
        with patch.object(host.asyncio, 'sleep', AsyncMock(side_effect=asyncio.CancelledError)):
            with self.assertRaises(asyncio.CancelledError):
                await host.paired_capture(session, record, lambda: None)
        self.assertEqual(calls, [True, False])
        self.assertTrue(record['disable_acknowledged'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
