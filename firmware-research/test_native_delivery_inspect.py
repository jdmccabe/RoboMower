"""Read-only retained-file boundaries; no radio."""
import struct
import unittest
import native_delivery_inspect as inspect
from ble_status import frame


class InspectorTests(unittest.TestCase):
    def test_fixed_stat_parser_rejects_another_file_or_trailing_data(self):
        name = inspect.install.package.assets('diagnostic')['name']
        raw = b'\0'+struct.pack('<III',137000,1,2)+name.encode()+b'\0'
        self.assertEqual(inspect.stat(raw,name)['bytes'],137000)
        for bad in (raw+b'X',raw[:-1],b'\1'+raw[1:]):
            with self.assertRaises(RuntimeError): inspect.stat(bad,name)

    def test_inspection_requires_full_owner_image_and_never_allows_control_or_auth(self):
        name = inspect.install.package.assets('diagnostic')['name']
        s = inspect.InspectSession(None,name); s.channel = 1
        def packet(op,data=b''): return frame(1,b'\0\xaf'+struct.pack('<HHH',*op,len(data))+data)
        with self.assertRaises(RuntimeError): s.prepare_request(packet((4826,9),b'\0'+name.encode()+b'\0'))
        s.identity_verified = s.image_verified = True
        s.prepare_request(packet((4826,9),b'\0'+name.encode()+b'\0'))
        for op,raw in (((4826,2),b'anything'),((4826,5),b'x'),((4826,7),b'x'),((4664,4),b'12'),
                       ((4664,10),b'\2'),((4842,1),bytes(196)),(inspect.OWNER.CYCLE,b'\3')):
            with self.assertRaises(RuntimeError): s.prepare_request(packet(op,raw))


if __name__=='__main__': unittest.main()
