"""Check the stock collector's request boundary using the pinned Main image."""
import struct
import unittest

from onboard_logger import inspect_bindings as native
from test_collector_diagnostics import PolicyVM
from unicorn import arm_const as arm

from prepare_collector_channel8 import COMMAND_PATH


START, STOP = (5612, 1), (5612, 2)
WRAPPERS = {START: 0x081A4436, STOP: 0x081A4446}
FRAME, INPUT = native.OUTPUT, native.OUTPUT + 0x100
CONTEXT, READY = 0xC0685BF8, 0x200466B7
SETTINGS_GET, POST, EVENT_HANDLER = 0x08037FB0, 0x080368E2, 0x080B749D
REGS = (arm.UC_ARM_REG_R0, arm.UC_ARM_REG_R1, arm.UC_ARM_REG_R2, arm.UC_ARM_REG_R3)


class AcquisitionFixture(native.NativeFixture):
    settings_stack_bytes = 256

    def __init__(self, image, channel, state, *, available=True, enabled=True, posted=True):
        super().__init__(image)
        self.cpu.mem_map(0xC0685000, 0xA000)
        self.cpu.mem_write(CONTEXT - 0x18, b'\1')
        self.cpu.mem_write(READY, b'\1')
        if channel < 10:
            self.cpu.mem_write(CONTEXT + 0xE40 * channel + 0xBE0, bytes([state]))
        self.cpu.mem_write(INPUT, struct.pack('<I', channel))
        self.flags = (available, enabled)
        self.posted = posted
        self.posts = []
        self.reply = None
        for address in (SETTINGS_GET, POST):
            self.cpu.hook_add(native.UC_HOOK_CODE, self.stub, begin=address, end=address)

    def stub(self, cpu, address, size, user):
        r0, r1, r2, r3 = (cpu.reg_read(register) for register in REGS)
        if address == SETTINGS_GET:
            assert r0 == 0x292 and r1 in (0, 1) and r2 == 1
            assert native.STACK - self.settings_stack_bytes <= r3 < native.STACK
            cpu.mem_write(r3, bytes([self.flags[r1]]))
            result = 1
        else:
            assert address == POST and r2 == EVENT_HANDLER
            self.posts.append((r0, r1))
            result = int(self.posted)
        cpu.reg_write(REGS[0], result)
        cpu.reg_write(arm.UC_ARM_REG_PC, cpu.reg_read(arm.UC_ARM_REG_LR))

    def hook(self, cpu, address, size, user):
        if address != native.CALLBACK:
            super().hook(cpu, address, size, user)
            return
        frame, status, length, pointer = (cpu.reg_read(register) for register in REGS)
        assert (frame, length, pointer) == (FRAME, 0, 0)
        self.reply = status
        cpu.reg_write(arm.UC_ARM_REG_PC, cpu.reg_read(arm.UC_ARM_REG_LR))

    def request(self, operation):
        self.cpu.mem_write(FRAME, struct.pack('<IHHHHI', 0, *operation, 0, 4, INPUT))
        self.call(WRAPPERS[operation], FRAME, native.CALLBACK | 1)
        assert self.reply is not None
        return self.reply, self.posts


class AcquisitionRouteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.image, _ = native.load()

    def test_stock_policy_requires_advanced_for_start_and_stop(self):
        vm = PolicyVM(self.image)
        for operation in (START, STOP):
            for level in range(6):
                with self.subTest(operation=operation, level=level):
                    self.assertEqual(vm.run(operation, level=level, payload=struct.pack('<I', 8)),
                                     0 if level == 3 else 5)

    def test_native_events_use_only_the_requested_channel_and_allowed_state(self):
        for operation, event in ((START, 0), (STOP, 9)):
            for channel in (0, 7, 8, 9, 10, 0xFFFFFFFF):
                for state in (0, 3, 6, 7, 8):
                    for available, enabled in ((True, True), (True, False), (False, True)):
                        with self.subTest(operation=operation, channel=channel, state=state,
                                          available=available, enabled=enabled):
                            vm = AcquisitionFixture(self.image, channel, state, available=available, enabled=enabled)
                            allowed = channel < 10 and available and enabled and ((state == 0) == (operation == START))
                            self.assertEqual(vm.request(operation), (0, [(event, channel)]) if allowed else (1, []))

    def test_native_success_reply_can_hide_a_rejected_event_post(self):
        for operation, state, event in ((START, 0, 0), (STOP, 6, 9)):
            vm = AcquisitionFixture(self.image, 8, state, posted=False)
            self.assertEqual(vm.request(operation), (0, [(event, 8)]))

    def test_path_acl_admits_the_probe_profile_and_protects_settings(self):
        acl, get_login = 0x08172FDA, 0x08031446
        initialized, = struct.unpack_from('<I', self.image, 0x08173080 - native.BASE)
        self.assertEqual(initialized, 0x2003A69C)
        paths = ((COMMAND_PATH.encode('ascii'), False), (b'Settings/Group.cfg', True))
        for level in (0, 2, 3):
            for path, protected in paths:
                for prefix in (b'', b'/'):
                    with self.subTest(level=level, path=path, prefix=prefix):
                        vm = native.NativeFixture(self.image)
                        vm.cpu.mem_write(initialized, b'\1')
                        vm.cpu.mem_write(native.OUTPUT, prefix + path + b'\0')

                        def login(cpu, address, size, user):
                            assert cpu.reg_read(REGS[0]) == 0x30123
                            cpu.reg_write(REGS[0], level)
                            cpu.reg_write(arm.UC_ARM_REG_PC, cpu.reg_read(arm.UC_ARM_REG_LR))

                        vm.cpu.hook_add(native.UC_HOOK_CODE, login, begin=get_login, end=get_login)
                        self.assertEqual(vm.call(acl, 0x30123, native.OUTPUT), int(not protected or level == 3))


if __name__ == '__main__':
    unittest.main(verbosity=2)
