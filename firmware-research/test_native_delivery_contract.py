"""Match the new data request to the existing fixed native SDK declaration."""
import os
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.server.collector_link import DataLink, TOKEN
from app.server.test_collector_delivery import DEVICE, KEY, SERIAL, native_file
from decode_collector_capture import model, method_index, scalar
from onboard_logger.native_delivery_bridge_vm import BridgeVM, IMAGE

BUILD = os.environ.get('NATIVE_DELIVERY_BUILD')


class NativeInputContractTests(unittest.TestCase):
    def test_pc_request_matches_original_metadata_and_native_record_width(self):
        meta = model()
        method, = method_index(meta)[(4826, 4)]
        types = {row['name']: row for row in meta['types']}
        width = sum(scalar(field['type'], types)[1][1] for field in method['inParams'])
        self.assertEqual(width, 8)
        self.assertIn('IAUTHENTICAITON_LEVEL_NONE', method['loginLevels'])
        protected, = method_index(meta)[(4804, 2)]
        self.assertNotIn('IAUTHENTICAITON_LEVEL_NONE', protected['loginLevels'])
        image = IMAGE.read_bytes()
        self.assertEqual(struct.unpack_from('<HHI', image, 0x24EB0)[:2], (4826, 4))
        self.assertEqual(struct.unpack_from('<I', image, 0x24EB8)[0], width)
        link = DataLink(type('Socket', (), {'settimeout': lambda self, value: None})())
        link.image_verified = True
        calls = []
        def rpc(major, minor, raw):
            calls.append(((major, minor), raw))
            _, packed = struct.unpack('<2I', raw)
            body = struct.pack('<9I', 4, 0, 0, 0, 0, 0xffffffff, 0, 0, packed & 0xffff)
            return 0, struct.pack('<I', len(body)) + body
        link._rpc = rpc
        for offset, maximum in ((0, 240), (240, 173), (32916, 1)):
            link.get(offset, maximum)
            op, raw = calls[-1]
            self.assertEqual(op, (4826, 4))
            self.assertEqual(len(raw), width)
            self.assertEqual(struct.unpack('<2I', raw), (TOKEN, offset | (maximum << 16)))

    @unittest.skipUnless(BUILD, 'Set the exact uninstalled NATIVE_DELIVERY_BUILD')
    def test_compiled_handler_accepts_fixed_width_and_rejects_old_shape(self):
        vm = BridgeVM(BUILD, {12: native_file(), 13: native_file(range(12,24))}, DEVICE, KEY, SERIAL)
        self.assertEqual(vm.get()[0], 0)
        self.assertEqual(vm.request('rmld_rpc_get', struct.pack('<4I', TOKEN, 4, 0, 240)), (-1, b''))
        self.assertEqual(vm.get(maximum=0xffff), (1, b''))
        self.assertTrue(vm.packet())


if __name__ == '__main__':
    unittest.main()
