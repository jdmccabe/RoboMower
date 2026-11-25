"""Fixed archived-upload cleanup fences, no physical device."""
import struct
import unittest
from unittest.mock import patch
import cleanup_owner_packages as h

def packet(op,data=b''):return h.frame(1,b'\0\xaf'+struct.pack('<HHH',*op,len(data))+data)
def entries():return {n:{} for n in h.NAMES}

class Scope(unittest.TestCase):
    def test_exact_archived_name_requires_arm_and_can_be_removed_only_once(self):
        name=sorted(h.NAMES)[0];s=h.CleanupSession(object(),{},entries())
        with self.assertRaises(RuntimeError):s.prepare_request(packet((4826,7),b'\0'+name.encode()+b'\0'))
        s.remove_armed=name;s.prepare_request(packet((4826,7),b'\0'+name.encode()+b'\0'))
        with self.assertRaises(RuntimeError):s.prepare_request(packet((4826,7),b'\0'+name.encode()+b'\0'))

    def test_maps_settings_other_packages_format_reset_pin_and_auth_forbidden(self):
        s=h.CleanupSession(object(),{},entries())
        for op,data in (((4826,7),b'\0Sites/ZoneMap.svg\0'),((4826,7),b'\0Configs/test\0'),
                        ((4826,7),b'\0cxu-bf74fa531cf04c04.bin\0'),((4826,14),b'\0'),
                        ((4826,5),b'x'),((4562,0),b''),((4664,10),b'\2'),((4736,0),b'\0')):
            with self.subTest(op=op):
                with self.assertRaises(RuntimeError):s.prepare_request(packet(op,data))

    def test_volume_and_path_must_match_exact_bytes(self):
        name=sorted(h.NAMES)[0];s=h.CleanupSession(object(),{},entries());s.remove_armed=name
        for data in (b'\1'+name.encode()+b'\0',b'\0../'+name.encode()+b'\0',b'\0/'+name.encode()+b'\0'):
            with self.assertRaises(RuntimeError):s.prepare_request(packet((4826,7),data))

    def test_remote_sha_keeps_raw_bytes_compressed_handling_off(self):
        s=h.CleanupSession(object(),{},entries());name=sorted(h.NAMES)[0]
        s.prepare_request(packet((5826,1),b'\1\0\0'+name.encode()+b'\0'))
        with self.assertRaises(RuntimeError):s.prepare_request(packet((5826,1),b'\1\1\0'+name.encode()+b'\0'))

    def test_default_offline_checks_backups_without_native_access(self):
        with patch.object(h.read,'BleakClient',side_effect=AssertionError('Hardware')):
            self.assertEqual(h.main([]),0)

class Replies(unittest.IsolatedAsyncioTestCase):
    async def test_hash_result_must_be_exact_and_bounded(self):
        s=h.CleanupSession(object(),{},entries());name=sorted(h.NAMES)[0]
        for result in ((1,b''),(0,b'\x20\0\0\0'+bytes(31))):
            with patch.object(s,'native',return_value=result):
                with self.assertRaises(RuntimeError):await s.file_sha(name)

if __name__=='__main__':unittest.main(verbosity=2)
