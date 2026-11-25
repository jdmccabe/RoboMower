"""Fresh ARM helper and unchanged native lease staging/cleanup fixtures.

I/O, timers, log output, bounded libc copy and backend transition are mocked.
Native lease add/remove, socket lookup/state/callback and connect staging run.
"""
import struct
import unittest

import prepare_logging_owner as patch
import logging_collector_workers as workers
from onboard_logger import inspect_bindings as native
from unicorn import arm_const as arm

CTX, DESC, TABLE = 0xC0000190, 0x20012000, 0x20012100
NET = 0xC06E1000
OWNER, DEFAULT = 0x4C474338, 0x080712E9
POST, TRANSITION, ADOPT = 0x0806082C, 0x0806FED0, 0x0806F044
TIMER_STOP, TIMER_START, LOG = 0x08036970, 0x0803695C, 0x0803FA7C
COPY = 0x080423DC
REGS = (arm.UC_ARM_REG_R0, arm.UC_ARM_REG_R1, arm.UC_ARM_REG_R2, arm.UC_ARM_REG_R3)


class OwnerVM(native.NativeFixture):
    def __init__(self, image):
        super().__init__(image)
        self.setup()

    def setup(self):
        self.cpu.mem_map(0xC0000000, 0x1000)
        self.cpu.mem_map(NET, 0x1000)
        self.cpu.mem_write(DESC, bytes([1, 0, 0, 0, 0, 0, 2, 0]) + struct.pack('<I', TABLE))
        self.cpu.mem_write(TABLE, struct.pack('<4I', 1, 0, 0, 0) + struct.pack('<4I', 4, 0, 0, 0))
        self.cpu.mem_write(CTX, struct.pack('<I', DESC))
        self.cpu.mem_write(CTX + 0xC, b'\1')
        self.cpu.mem_write(CTX + 0x14, struct.pack('<I', 0x2222))
        self.cpu.mem_write(self.net(1), struct.pack('<IBBH', 1, 1, 0, 4) + struct.pack('<I', DEFAULT))
        self.calls, self.post_ok, self.adopt_ok = [], True, True
        self.values = {0x0803EB66: 1, 0x080872FC: 1, 0x0810420A: 0}
        for fn in (*self.values, POST, TRANSITION, ADOPT, TIMER_STOP, TIMER_START, LOG, COPY, DEFAULT & ~1):
            self.cpu.hook_add(native.UC_HOOK_CODE,
                lambda c, a, s, u: OwnerVM.stub(self, c, a, s, u), begin=fn, end=fn)

    @staticmethod
    def net(socket):
        return NET + 8 + {1: 1, 4: 5}[socket] * 0xDC

    def write(self, cpu, access, address, size, value, user):
        if 0xC0000000 <= address and address + size <= 0xC0001000:
            return
        if NET <= address and address + size <= NET + 0x1000:
            return
        return super().write(cpu, access, address, size, value, user)

    def u32(self, address):
        return struct.unpack('<I', bytes(self.cpu.mem_read(address, 4)))[0]

    def set_state(self, value):
        self.cpu.mem_write(CTX + 0xC, bytes([value]))

    def net_state(self, value, socket=1):
        self.cpu.mem_write(self.net(socket) + 0xB8, struct.pack('<I', value))

    def owners(self, *values):
        if values:
            self.cpu.mem_write(CTX + 0x18, struct.pack('<3I', *(list(values) + [0] * (3 - len(values)))))
        return struct.unpack('<3I', bytes(self.cpu.mem_read(CTX + 0x18, 12)))

    def stub(self, cpu, address, size, user):
        args = tuple(cpu.reg_read(r) for r in REGS)
        result = 1
        if address in self.values:
            result = self.values[address]
        elif address == COPY:
            # The unchanged ROM's word-copy IT/branch loop hits a Unicorn
            # M-class translation error at80423e4. This exact bounded adapter
            # receives the native caller's actual pointer/width arguments.
            assert args[0] == self.net(1) + 0x36 and args[2] == 100
            raw = bytes(cpu.mem_read(args[1], 100))
            assert raw == b'192.168.50.10'.ljust(100, b'\0')
            cpu.mem_write(args[0], raw)
            result = args[0]
        elif address == POST:
            assert args[0] == 4 and args[1] in (0x113E4, 0x213E4), args
            self.calls.append(('open' if args[1] == 0x113E4 else 'disconnect', args[0]))
            result = int(self.post_ok)
        elif address == TRANSITION:
            assert args[0] == CTX and args[1] == 1
            self.calls.append(('backend_state', args[1]))
            self.set_state(1)
        elif address == ADOPT:
            assert args[:2] == (1, OWNER) and OWNER in self.owners()
            assert self.u32(self.net(1) + 0xB8) == 2
            self.calls.append(('adopt_connected', 1))
            result = int(self.adopt_ok)
            if result:
                self.set_state(3)
                self.cpu.mem_write(self.net(1) + 8, struct.pack('<I', DEFAULT))
        elif address == TIMER_STOP:
            assert args[0] == 0x2222
            self.calls.append(('timer_stop', args[0]))
        elif address == TIMER_START:
            assert args[:3] == (0x2222, 5000, 1)
            self.calls.append(('timer_restore', args[:3]))
        elif address == DEFAULT & ~1:
            self.calls.append(('forward', args[:2]))
        else:
            assert address == LOG
        cpu.reg_write(REGS[0], result)
        cpu.reg_write(arm.UC_ARM_REG_PC, cpu.reg_read(arm.UC_ARM_REG_LR))

    def call(self, address, *args):
        self.done = False
        return super().call(address, *args)

    def tick(self, cycle):
        return self.call(patch.artifacts()[1]['mlog_network_tick'], cycle)

    def event(self, event=0x1F200002, socket=1):
        return self.call(patch.artifacts()[1]['mlog_network_event'], event, socket)


class NativeOwnerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.before = workers.candidate(workers.before.read_bytes())
        cls.image = patch.build(cls.before)
        cls.symbols = patch.artifacts()[1]

    def test_real_native_cleanup_closes_an_unleased_socket_but_preserves_our_owner(self):
        unleased = OwnerVM(self.image)
        unleased.net_state(2)
        unleased.call(0x0806F0A6, 1, 0x258)
        self.assertIn(('disconnect', 4), unleased.calls)
        owned = OwnerVM(self.image)
        owned.tick(12)
        owned.net_state(2)
        owned.calls.clear()
        owned.call(0x0806F0A6, 1, 0x258)
        self.assertIn(OWNER, owned.owners())
        self.assertFalse(any(row[0] == 'disconnect' for row in owned.calls))

    def test_native_connect_stages_the_exact_host_and_owns_before_posting(self):
        vm = OwnerVM(self.image)
        vm.tick(12)
        self.assertEqual(vm.owners(), (OWNER, 0, 0))
        self.assertEqual(vm.calls, [('timer_stop', 0x2222), ('open', 4)])
        self.assertEqual(bytes(vm.cpu.mem_read(vm.net(1) + 0x36, 100)), b'192.168.50.10'.ljust(100, b'\0'))
        self.assertEqual(bytes(vm.cpu.mem_read(vm.net(1) + 0x34, 2)), struct.pack('<H', 59747))
        self.assertEqual(vm.u32(vm.net(1) + 8), self.symbols['mlog_network_event'] | 1)

    def test_cadence_and_foreign_or_unready_resources_refuse_without_a_lease(self):
        for cycle in (0, 1, 11, 13, 0xFFFFFFFF):
            vm = OwnerVM(self.image)
            vm.tick(cycle)
            self.assertEqual(vm.calls, [])
            self.assertEqual(vm.owners(), (0, 0, 0))
        for kind in ('foreign_owner', 'backend_busy', 'wifi_busy', 'cellular_busy', 'power', 'radio', 'auto', 'tls'):
            vm = OwnerVM(self.image)
            if kind == 'foreign_owner': vm.owners(0x258)
            elif kind == 'backend_busy': vm.set_state(6)
            elif kind == 'wifi_busy': vm.net_state(2)
            elif kind == 'cellular_busy':
                vm.cpu.mem_write(vm.net(4) + 4, b'\1')
                vm.net_state(2, 4)
            elif kind == 'power': vm.values[0x0803EB66] = 4
            elif kind == 'radio': vm.values[0x080872FC] = 0
            elif kind == 'auto': vm.values[0x0810420A] = 1
            else: vm.cpu.mem_write(vm.net(1) + 0xDB, b'\1')
            with self.subTest(kind=kind):
                prior = vm.owners()
                vm.tick(12)
                self.assertEqual(vm.calls, [])
                self.assertEqual(vm.owners(), prior)

    def test_connected_socket_adoption_reinstalls_the_mux_and_forwards_later_events(self):
        vm = OwnerVM(self.image)
        vm.tick(12)
        vm.net_state(2)
        vm.calls.clear()
        vm.event()
        self.assertEqual(vm.calls, [('adopt_connected', 1)])
        self.assertEqual(vm.u32(vm.net(1) + 8), self.symbols['mlog_network_event'] | 1)
        vm.event(0x1F200006)
        self.assertEqual(vm.calls[-1], ('forward', (0x1F200006, 1)))

    def test_disconnect_removes_only_our_native_lease_and_restores_callback(self):
        for foreign in (0, 0x258):
            vm = OwnerVM(self.image)
            vm.tick(12)
            vm.net_state(2)
            vm.event()
            if foreign: vm.owners(OWNER, foreign)
            vm.net_state(0)
            vm.calls.clear()
            vm.event(0x1F200003)
            self.assertNotIn(OWNER, vm.owners())
            self.assertEqual(foreign in vm.owners(), bool(foreign) if foreign else True)
            self.assertEqual(vm.u32(vm.net(1) + 8), DEFAULT)
            self.assertEqual(vm.calls[-1], ('forward', (0x1F200003, 1)))

    def test_failed_open_and_stale_pending_connect_release_without_same_period_retry(self):
        vm = OwnerVM(self.image)
        vm.post_ok = False
        vm.tick(12)
        self.assertNotIn(OWNER, vm.owners())
        self.assertEqual(vm.u32(vm.net(1) + 8), DEFAULT)
        self.assertIn(('timer_restore', (0x2222, 5000, 1)), vm.calls)
        pending = OwnerVM(self.image)
        pending.tick(12)
        pending.net_state(1)
        pending.calls.clear()
        pending.tick(24)
        self.assertNotIn(OWNER, pending.owners())
        self.assertIn(('disconnect', 4), pending.calls)
        self.assertFalse(any(row[0] == 'open' for row in pending.calls))

    def test_target_drift_yields_without_removing_a_foreign_owner(self):
        vm = OwnerVM(self.image)
        vm.tick(12)
        vm.owners(OWNER, 0x258)
        vm.set_state(6)
        vm.net_state(2)
        vm.cpu.mem_write(vm.net(1) + 0x36, b'other\0')
        vm.event()
        self.assertEqual(vm.owners(), (0, 0x258, 0))
        self.assertEqual(vm.u32(vm.net(1) + 8), DEFAULT)

    def test_image_delta_remains_in_tick_erased_annex_and_footer(self):
        native_end = 0x08020000 + struct.unpack_from('<I', self.image, 0x1FFF04)[0]
        self.assertGreaterEqual(native_end, patch.LOW + len(patch.artifacts()[0]))
        self.assertEqual(self.image[:patch.controller.TICK - native.BASE], self.before[:patch.controller.TICK - native.BASE])
        self.assertEqual(self.image[patch.controller.PATH - native.BASE:patch.SHIM - native.BASE],
                         self.before[patch.controller.PATH - native.BASE:patch.SHIM - native.BASE])
        with self.assertRaises(ValueError):
            patch.build(workers.before.read_bytes())

    def test_unchanged_native_connected_socket_selection_posts_adoption_without_host_lookup(self):
        vm = OwnerVM(self.image)
        vm.net_state(2)
        posted = []

        def boundary(cpu, address, size, user):
            if address == 0x0806F2F6:
                raise AssertionError('Connected native adoption must not look up the vendor host')
            if address == 0x080368E2:
                posted.append(tuple(cpu.reg_read(r) for r in REGS[:3]))
                cpu.emu_stop()

        for address in (0x0806F2F6, 0x080368E2):
            vm.cpu.hook_add(native.UC_HOOK_CODE, boundary, begin=address, end=address)
        vm.cpu.reg_write(arm.UC_ARM_REG_R4, CTX)
        vm.cpu.reg_write(arm.UC_ARM_REG_R5, 0)
        vm.cpu.reg_write(arm.UC_ARM_REG_SP, native.STACK - 128)
        vm.cpu.reg_write(arm.UC_ARM_REG_LR, native.RETURN | 1)
        # This unchanged entry-state2 window selects the already connected
        # socket and posts event2/backend1. Deliberately stop at that scheduler
        # boundary; no RTOS, live protocol handshake or hardware is simulated.
        vm.cpu.emu_start(0x08070079, native.RETURN, count=2000)
        self.assertEqual(len(posted), 1)
        self.assertEqual(posted[0][:2], (2, 1))
        self.assertEqual(vm.u32(CTX + 4), 0)
        self.assertEqual(vm.u32(vm.net(1) + 8), DEFAULT)

    def test_real_maintenance_shim_preserves_receipt_and_only_native_role3_can_open(self):
        from test_logging_collector import Maintenance

        class Integrated(Maintenance):
            net = staticmethod(OwnerVM.net)
            u32, set_state, net_state, owners = OwnerVM.u32, OwnerVM.set_state, OwnerVM.net_state, OwnerVM.owners

            def __init__(self, image, role):
                super().__init__(image, 0, level=role)
                self.cpu.mem_write(patch.controller.CONTEXT + 0xE30, struct.pack('<I', 12))
                OwnerVM.setup(self)

            def write(self, cpu, access, address, size, value, user):
                if 0xC0000000 <= address and address + size <= 0xC0001000:
                    return
                if NET <= address and address + size <= NET + 0x1000:
                    return
                return super().write(cpu, access, address, size, value, user)

        for role in range(6):
            vm = Integrated(self.image, role)
            status, raw = vm.request()
            self.assertEqual(status, 0)
            value = workers.patch.profile.receipt(raw)
            self.assertEqual((value['collector_cycle'], value['application_restarts'], value['login_level']), (12, 77, role))
            self.assertTrue(value['flush_requested'])
            self.assertEqual(any(c[0] == 'open' for c in vm.calls), role == 3)


if __name__ == '__main__':
    unittest.main(verbosity=2)
