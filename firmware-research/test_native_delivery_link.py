"""PC native link through compiled ARM adapter to the durable app inbox.

The socket, public image getter and filesystem/OS are modeled. No mower I/O.
"""
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.server.collector_link import DataLink, deliver
from app.server.collector_store import CollectorProfile, CollectorStore
from app.server.test_collector_delivery import DEVICE, KEY, MID, SERIAL, native_file
from app.server.test_collector_link import NativePeer
from onboard_logger.native_delivery_bridge_vm import BASE, BridgeVM

BUILD = os.environ.get('NATIVE_DELIVERY_BUILD')


@unittest.skipUnless(BUILD, 'Set the exact uninstalled NATIVE_DELIVERY_BUILD path')
class NativeDeliveryLinkTests(unittest.TestCase):
    def test_pc_protocol_and_arm_adapter_import_after_interrupted_ack_and_pc_restart(self):
        files = {12: native_file(), 13: native_file(range(12, 24)), 14: native_file(range(24,36))}
        vm = BridgeVM(BUILD, files, DEVICE, KEY, SERIAL)
        image = bytes(vm.cpu.mem_read(BASE, 0x200000))
        def dispatch(operation, arguments):
            name = 'rmld_rpc_get' if operation == (4826, 4) else 'rmld_rpc_ack'
            return vm.request(name, arguments)
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / 'private/native-delivery-20261121') as folder:
            path = Path(folder) / 'inbox.sqlite3'
            profiles = {DEVICE: CollectorProfile(MID, SERIAL, KEY)}
            peer = NativePeer(image, dispatch)
            peer.ask_backend_registration = True
            peer.drop_ack = True
            with self.assertRaises(EOFError):
                deliver(DataLink(peer,seconds=25,defer_backend_registration=True), SERIAL, image, CollectorStore(path), profiles)
            first = CollectorStore(path).saved_logs(MID, SERIAL)['files']
            self.assertEqual(len(first), 1)
            peer = NativePeer(image, dispatch)
            peer.ask_backend_registration = True
            result = deliver(DataLink(peer,seconds=25,defer_backend_registration=True), SERIAL, image, CollectorStore(path), profiles)
            self.assertEqual(result, dict(files=2, new_files=1, new_samples=12, duplicate_files=1, empty=True))
            self.assertTrue(peer.closed)
            self.assertFalse(getattr(peer,'registration_refused',False))
            self.assertEqual(vm.files, files)
            self.assertFalse(vm.handles)
            self.assertEqual((vm.allocations, vm.timers), (1, 1))
            self.assertEqual(CollectorStore(path).boot_window(MID, SERIAL)[0][0]['samples'], 24)


if __name__ == '__main__':
    unittest.main()
