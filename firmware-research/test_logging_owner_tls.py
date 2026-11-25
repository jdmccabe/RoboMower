import struct
import unittest

import prepare_logging_owner_tls as patch
from test_logging_owner import OwnerVM, OWNER, DEFAULT
from onboard_logger import inspect_bindings as native


class TlsAbi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.before = patch.original()
        cls.image = patch.build(cls.before)

    def test_only_wrong_flag_operands_and_footer_change(self):
        allowed = {a - native.BASE + 2 for a in patch.SITES} | set(range(0x1FFF08, 0x1FFF10))
        changed = {i for i, (a, b) in enumerate(zip(self.before, self.image)) if a != b}
        self.assertTrue(changed <= allowed)
        self.assertTrue({a - native.BASE + 2 for a in patch.SITES} <= changed)
        patch.previous.patch.controller.native.check_footer(self.image)

    def test_actual_native_getters_distinguish_tls_and_external_availability(self):
        for tls in (False, True):
            for external in (False, True):
                vm = OwnerVM(self.before)
                vm.cpu.mem_write(vm.net(1) + 0xD9, bytes([tls]))
                vm.cpu.mem_write(vm.net(1) + 0xDB, bytes([external]))
                self.assertEqual(vm.call(0x0808754A, 1, native.OUTPUT), 1)
                self.assertEqual(bytes(vm.cpu.mem_read(native.OUTPUT, 1)), bytes([tls]))
                self.assertEqual(vm.call(0x080874E0, 1, native.OUTPUT), 1)
                self.assertEqual(bytes(vm.cpu.mem_read(native.OUTPUT, 1)), bytes([external]))

    def test_archived_defect_reproduces_and_corrected_guard_uses_tls_only(self):
        for tls in (False, True):
            for external in (False, True):
                for image, permits in ((self.before, not external), (self.image, not tls)):
                    vm = OwnerVM(image)
                    vm.cpu.mem_write(vm.net(1) + 0xD9, bytes([tls]))
                    vm.cpu.mem_write(vm.net(1) + 0xDB, bytes([external]))
                    vm.tick(12)
                    self.assertEqual(('open', 4) in vm.calls, permits)
                    self.assertEqual(OWNER in vm.owners(), permits)

    def test_foreign_busy_unready_guards_and_owned_cleanup_remain(self):
        for kind in ('foreign', 'backend', 'wifi', 'cellular', 'power', 'radio', 'auto'):
            vm = OwnerVM(self.image)
            # Exercise the real external-available value with TLS off.
            vm.cpu.mem_write(vm.net(1) + 0xDB, b'\1')
            if kind == 'foreign': vm.owners(0x258)
            elif kind == 'backend': vm.set_state(6)
            elif kind == 'wifi': vm.net_state(2)
            elif kind == 'cellular':
                vm.cpu.mem_write(vm.net(4) + 4, b'\1'); vm.net_state(2, 4)
            elif kind == 'power': vm.values[0x0803EB66] = 4
            elif kind == 'radio': vm.values[0x080872FC] = 0
            else: vm.values[0x0810420A] = 1
            owners = vm.owners();vm.tick(12)
            self.assertEqual(vm.calls, [])
            self.assertEqual(vm.owners(), owners)
        vm = OwnerVM(self.image)
        vm.cpu.mem_write(vm.net(1) + 0xDB, b'\1');vm.tick(12)
        vm.net_state(2);vm.event();vm.owners(OWNER, 0x258)
        vm.net_state(0);vm.event(0x1F200003)
        self.assertEqual(vm.owners(), (0, 0x258, 0))
        self.assertEqual(vm.u32(vm.net(1) + 8), DEFAULT)


if __name__ == '__main__':
    unittest.main()
