"""Compiled adapter plus exact native profile/timer code, mocked OS/filesystem."""
import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.server.collector_protocol import encode_file
from app.server.collector_store import CollectorProfile, CollectorStore
from app.server.test_collector_delivery import DEVICE, KEY, MID, SERIAL, native_file
from onboard_logger.native_delivery_bridge_vm import BridgeVM, CONFIG, EXT, HEAP, POOL, CACHE

BUILD = os.environ.get('NATIVE_DELIVERY_BUILD')


@unittest.skipUnless(BUILD, 'Set the exact uninstalled NATIVE_DELIVERY_BUILD path')
class NativeDeliveryBridgeTests(unittest.TestCase):
    def vm(self, files=None):
        return BridgeVM(BUILD, {12: native_file(), 13: native_file(range(12,24))} if files is None else files, DEVICE, KEY, SERIAL)

    def test_read_only_source_durable_ack_duplicate_and_reboot_interoperate(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / 'private/native-delivery-20261121') as folder:
            inbox = CollectorStore(Path(folder) / 'inbox.sqlite3')
            profiles = {DEVICE: CollectorProfile(MID, SERIAL, KEY)}
            files = {12: native_file(), 13: native_file(range(12, 24)), 14: native_file(range(24,36))}
            vm = self.vm(files)
            packet = vm.packet()
            self.assertEqual(packet, encode_file(DEVICE, SERIAL, 12, files[12], KEY))
            ack, _ = inbox.accept(packet, profiles)
            wrong = ack[:-1] + bytes([ack[-1] ^ 1])
            self.assertEqual(vm.acknowledge(wrong), (1, b''))
            self.assertEqual(vm.packet(), packet)
            reboot = self.vm(files)
            self.assertEqual(reboot.packet(), packet)
            same_ack, result = inbox.accept(reboot.packet(), profiles)
            self.assertEqual(same_ack, ack)
            self.assertEqual(result['new_files'], 0)
            self.assertEqual(vm.acknowledge(ack)[0], 0)
            second = vm.packet()
            self.assertEqual(vm.acknowledge(ack)[0], 0)
            self.assertEqual(vm.packet(), second)
            ack2, result = inbox.accept(second, profiles)
            self.assertEqual(result['new_samples'], 12)
            self.assertEqual(vm.acknowledge(ack2)[0], 0)
            self.assertEqual(vm.files, files)
            self.assertEqual(vm.handles, {})
            self.assertEqual((vm.allocations, vm.timers, vm.frees), (1, 1, 0))
            self.assertEqual(vm.u32(POOL + 395 * 28), 1)
            self.assertEqual(bytes(vm.cpu.mem_read(POOL + 22, 4)), bytes(4))
            self.assertLess(0x2004F000 - vm.stack_low, 4096)

    def test_legacy_requests_delegate_and_invalid_limits_do_not_allocate(self):
        vm = self.vm()
        for name, body in (('rmld_rpc_get', bytes(4)), ('rmld_rpc_get', struct.pack('<4I', 0x4C474338, 1, 0, 0)),
                           ('rmld_rpc_ack', struct.pack('<3I', 0x4C474338, 3, 1))):
            self.assertEqual(vm.request(name, body), (-1, b''))
        for maximum in (0, 241, 0xFFFF):
            self.assertEqual(vm.get(maximum=maximum), (1, b''))
        self.assertEqual((vm.allocations, vm.timers), (0, 0))
        self.assertEqual(len(vm.calls), 3)

    def test_bad_provision_exhausted_pool_heap_and_null_allocation_refuse(self):
        for condition in ('crc', 'pool', 'pool_uninitialized', 'heap', 'null'):
            with self.subTest(condition=condition):
                vm = self.vm()
                if condition == 'crc':
                    vm.set32(CONFIG + 60, vm.u32(CONFIG + 60) ^ 1)
                elif condition == 'pool':
                    for index in range(395):
                        vm.cpu.mem_write(POOL + index * 28 + 21, b'\1')
                elif condition == 'pool_uninitialized':
                    vm.cpu.mem_write(POOL + 395 * 28 + 4, b'\0')
                elif condition == 'heap':
                    vm.set32(HEAP + 12, 319)
                else:
                    vm.null_allocation = True
                self.assertEqual(vm.get(), (1, b''))
                self.assertEqual(vm.timers, 0)
                self.assertFalse(vm.calls)
                self.assertEqual(vm.allocations, int(condition == 'null'))

    def test_close_failure_keeps_one_owned_handle_and_partial_read_retries(self):
        vm = self.vm()
        vm.close_failure = True
        for _ in range(3):
            code, _ = vm.get()
            self.assertEqual(code, 0)
        self.assertEqual(len(vm.handles), 1)
        self.assertEqual(sum(call[0] == 'open' for call in vm.calls), 1)
        vm.close_failure = False
        packet = vm.packet()
        self.assertEqual(vm.handles, {})
        self.assertEqual(packet, encode_file(DEVICE, SERIAL, 12, vm.files[12], KEY))
        failed = self.vm()
        self.assertEqual(failed.get()[0], 0)  # Select only.
        failed.read_failure = True
        code, raw = failed.get()
        self.assertEqual(code, 0)
        state = struct.unpack_from('<8I', raw)
        self.assertEqual((state[0], state[1], state[5]), (5, 2, 0xFFFFFFFF))
        self.assertFalse(failed.handles)
        failed.read_failure = False
        self.assertEqual(failed.packet(), packet)

    def test_empty_new_file_missing_and_oversize_sources_are_bounded(self):
        vm = self.vm({})
        code, raw = vm.get()
        self.assertEqual(code, 0)
        self.assertEqual(struct.unpack_from('<I', raw)[0], 4)
        vm.files = {11: b'', 13: b'x' * 32769, 14: native_file(), 15: native_file(range(12,24))}
        self.assertEqual(vm.packet(), encode_file(DEVICE, SERIAL, 14, vm.files[14], KEY))
        self.assertEqual(vm.handles, {})
        opened = [call[1] for call in vm.calls if call[0] == 'open']
        self.assertEqual(opened[:4], [11, 12, 13, 14])

    def test_newest_file_waits_for_the_next_native_number(self):
        vm = self.vm({12: native_file()})
        code, raw = vm.get()
        self.assertEqual(code, 0)
        self.assertEqual(struct.unpack_from('<I', raw)[0], 4)
        self.assertFalse(vm.calls)
        vm.files[13] = native_file(range(12,24))
        self.assertEqual(vm.packet(), encode_file(DEVICE, SERIAL, 12, vm.files[12], KEY))

    def test_wrong_profile_and_concurrent_call_do_not_read_or_advance(self):
        vm = self.vm()
        vm.set32(CACHE + 0x348, 5001)
        code, raw = vm.get()
        self.assertEqual(code, 0)
        self.assertEqual(struct.unpack_from('<I', raw)[0], 1)
        self.assertFalse(vm.calls)
        vm.set32(CACHE + 0x348, 5000)
        self.assertEqual(vm.get()[0], 0)
        before = list(vm.calls)
        vm.set32(EXT + 16, 1)
        self.assertEqual(vm.get(), (1, b''))
        self.assertEqual(vm.calls, before)
        vm.set32(EXT + 16, 0)
        self.assertEqual(vm.packet(), encode_file(DEVICE, SERIAL, 12, vm.files[12], KEY))


if __name__ == '__main__':
    unittest.main()
