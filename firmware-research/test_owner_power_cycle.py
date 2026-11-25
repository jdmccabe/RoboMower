"""Native queue/argument checks and owner-only host guards; no hardware."""
import asyncio
from copy import deepcopy
import json
import struct
import time
import unittest
from unittest.mock import AsyncMock

import owner_power_cycle as owner
from ble_status import frame
from onboard_logger.inspect_bindings import (NativeFixture, OUTPUT, RETURN, CALLBACK,
    UC_HOOK_CODE, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_LR, UC_ARM_REG_PC)


def ready(role=1):
    return dict(battery=63, state=2, error=0, driver=0, power=1, fota=1,
                connection=0, auto_fota=0, apply=0, pin_required=0, ready=1, level=role)


def packet(op, data=b''):
    return frame(1, b'\0\xaf' + struct.pack('<HHH', *op, len(data)) + data)


class PowerVM(NativeFixture):
    def __init__(self, image, value):
        self.calls, self.native_writes, self.replies = [], [], []
        self.context = struct.unpack_from('<I', image, 0x3F6FC)[0]
        super().__init__(image)
        self.cpu.mem_write(self.context, b'\xa5' * 4)
        self.cpu.mem_write(OUTPUT, struct.pack('<IHHHHI', 1, *owner.CYCLE, 0, 1, OUTPUT + 0x100))
        self.cpu.mem_write(OUTPUT + 0x100, bytes([value]))
        self.cpu.hook_add(UC_HOOK_CODE, self.route)

    def write(self, cpu, access, address, size, value, user):
        if self.context <= address and address + size <= self.context + 2:
            self.native_writes.append((address - self.context, size, value))
            return
        super().write(cpu, access, address, size, value, user)

    def hook(self, cpu, address, size, user):
        if address == CALLBACK:
            self.replies.append(tuple(cpu.reg_read(r) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)))
            cpu.reg_write(UC_ARM_REG_PC, cpu.reg_read(UC_ARM_REG_LR))
        else:
            super().hook(cpu, address, size, user)

    def route(self, cpu, address, size, user):
        if address in (0x0803FA7C, 0x080368E2):
            if address == 0x080368E2:
                self.calls.append(('queued_event', cpu.reg_read(UC_ARM_REG_R0)))
            cpu.reg_write(UC_ARM_REG_R0, 1)
            cpu.reg_write(UC_ARM_REG_PC, cpu.reg_read(UC_ARM_REG_LR))
            return
        assert (address in (RETURN, CALLBACK) or 0x0803EC44 <= address < 0x0803EC70
                or 0x081A6F6A <= address < 0x081A6F90), hex(address)


class NativePower(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.image = owner.audit()

    def test_native_rpc_uses_raw_cycle3_and_queues_event_without_flash_or_settings(self):
        vm = PowerVM(self.image, 3)
        vm.call(0x081A6F80, OUTPUT, CALLBACK | 1)
        self.assertEqual(vm.native_writes, [(1, 1, 1), (0, 1, 3)])
        self.assertEqual(vm.calls, [('queued_event', 3)])
        self.assertEqual(vm.replies, [(OUTPUT, 0, 0, 0)])
        self.assertEqual(bytes(vm.cpu.mem_read(vm.context, 4)), b'\3\1\xa5\xa5')

    def test_native_argument_is_one_byte_and_no_duration_unit_is_assumed(self):
        for value in (0, 255):
            vm = PowerVM(self.image, value)
            vm.call(0x081A6F80, OUTPUT, CALLBACK | 1)
            self.assertEqual(vm.native_writes[-1], (0, 1, value))
            self.assertEqual(len(vm.replies), 1)


class HostGuards(unittest.TestCase):
    def session(self):
        s = owner.CycleSession(None)
        s.channel = 1
        s.identity_verified = s.image_verified = s.operator_verified = s.login_attempted = True
        return s

    def test_stopped_and_qualified_paused_are_admitted_at_owner_25_percent_limit(self):
        for state in (2, 5):
            v = ready()
            v.update(state=state, battery=25)
            owner.admit(v, 1)

    def test_fresh_state_power_driver_and_authentication_gates_refuse(self):
        for key, value in dict(battery=24, state=6, error=1, driver=1, power=4,
                               fota=4, connection=1, auto_fota=1, apply=1, ready=0, level=2).items():
            v = ready()
            v[key] = value
            with self.assertRaises(RuntimeError, msg=key): owner.admit(v, 1)
        v = ready()
        del v['error']
        with self.assertRaises(RuntimeError): owner.admit(v, 1)
        v = ready()
        v['driver'] = False
        with self.assertRaises(RuntimeError): owner.admit(v, 1)

    def test_cycle_requires_all_owner_proofs_and_fresh_arm(self):
        for flag in ('identity_verified', 'image_verified', 'operator_verified', 'login_attempted'):
            s = self.session()
            setattr(s, flag, False)
            with self.assertRaises(RuntimeError, msg=flag): s.arm_cycle(ready())
        s = self.session()
        with self.assertRaises(RuntimeError): s.prepare_request(packet(owner.CYCLE, b'\3'))
        s.arm_cycle(ready())
        s.cycle_until = time.monotonic() - 1
        with self.assertRaises(RuntimeError): s.prepare_request(packet(owner.CYCLE, b'\3'))

    def test_cycle_is_one_shot_including_a_lost_acknowledgement(self):
        s = self.session()
        s.arm_cycle(ready())
        s.prepare_request(packet(owner.CYCLE, b'\3'))
        self.assertTrue(s.cycle_sent)
        with self.assertRaises(RuntimeError): s.prepare_request(packet(owner.CYCLE, b'\3'))
        with self.assertRaises(RuntimeError): s.arm_cycle(ready())

    def test_only_raw_cycle3_is_available_and_no_vendor_login_or_auth_disable(self):
        for op, data in [(owner.CYCLE, b'\4'), (owner.CYCLE, b'\3\0'),
                         ((4664, 10), b'\2'), ((4664, 11), bytes(256)),
                         ((5124, 3), b'\0'), ((4842, 1), bytes(196)),
                         ((4826, 5), b'anything'), ((4562, 0), b''), ((4586, 4), b'')]:
            s = self.session()
            s.arm_cycle(ready())
            with self.assertRaises(RuntimeError, msg=str(op)): s.prepare_request(packet(op, data))


class ReaderTests(unittest.IsolatedAsyncioTestCase):
    async def test_all_128_fingerprints_are_checked_before_marking_image_verified(self):
        image = owner.IMAGE.read_bytes()
        s = owner.CycleSession(None)
        async def rpc(op, data=b''):
            if op == (4674, 2): return b''
            self.assertEqual(op, (5826, 1))
            offset = int(data[-7:-1], 16)
            return struct.pack('<I', 32) + owner.sha256(image[offset:offset + 0x4000]).digest()
        s.rpc = rpc
        rows = []
        await owner.fingerprints(s, image, rows, lambda: None)
        self.assertEqual(len(rows), 128)
        self.assertTrue(s.image_verified)

    async def test_bad_fingerprint_stops_without_image_authority(self):
        s = owner.CycleSession(None)
        async def rpc(op, data=b''):
            return b'' if op == (4674, 2) else struct.pack('<I', 32) + bytes(32)
        s.rpc = rpc
        with self.assertRaises(RuntimeError):
            await owner.fingerprints(s, owner.IMAGE.read_bytes(), [], lambda: None)
        self.assertFalse(s.image_verified)
        self.assertFalse(s.cycle_sent)

    async def test_generic_rpc_can_never_submit_a_pin(self):
        with self.assertRaises(RuntimeError):
            await owner.CycleSession(None).rpc((4664, 4), b'\0\0')


if __name__ == '__main__':
    unittest.main()
