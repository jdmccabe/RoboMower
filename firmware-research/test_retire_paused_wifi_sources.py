"""Known archived-file cleanup has no wildcard, write, GC or retry path."""
import struct
import unittest
from unittest.mock import AsyncMock,Mock,patch
from ble_status import frame
import retire_paused_wifi_sources as tool


class CleanupTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.expected={'cxu-0000000000000000.bin':b'archived source'}
        self.session=tool.SourceSession(Mock(),self.expected)

    def packet(self,op,data):
        return frame(self.session.channel,b'\0\xaf'+struct.pack('<HHH',*op,len(data))+data)

    def test_only_complete_matching_readbacks_authorize_sources(self):
        good={'name':next(iter(self.expected)),'bytes':15,'sha256':tool.host.sha(b'archived source')}
        good['bytes']=len(b'archived source')
        tool.verified_sources({'file_readbacks':[good]},self.expected)
        for items in ([],[good,good],[good|{'bytes':0}],[good|{'sha256':'00'}],[good|{'name':'maps.bin'}]):
            with self.assertRaises(RuntimeError):tool.verified_sources({'file_readbacks':items},self.expected)

    def test_remove_requires_arming_exact_path_and_unused_claim(self):
        path=b'\0cxu-0000000000000000.bin\0'
        with self.assertRaises(RuntimeError):self.session.prepare_request(self.packet((4826,7),path))
        self.session.removal_armed=True
        with self.assertRaises(RuntimeError):self.session.prepare_request(self.packet((4826,7),b'\0map.jbor\0'))
        self.session.prepare_request(self.packet((4826,7),path))
        with self.assertRaises(RuntimeError):self.session.prepare_request(self.packet((4826,7),path))

    def test_create_write_format_gc_auth_and_motion_are_blocked(self):
        for op,data in (((4826,2),b'\0\0\1\1\1cxu-0000000000000000.bin\0'),((4826,5),b'anything'),
                        ((4826,14),b'\0'),((4956,1),b'\0'),((4956,2),b'\0\1'),((4842,1),b''),
                        ((4562,0),b''),((5296,8),b''),((4664,10),b'\2'),((5000,0),b'')):
            with self.assertRaises(RuntimeError):self.session.prepare_request(self.packet(op,data))

    async def test_uncertain_remove_is_recorded_and_never_replayed(self):
        s=Mock(rpc=AsyncMock(return_value=(1,b'')))
        record={};persist=Mock()
        with self.assertRaisesRegex(RuntimeError,'no retry'):
            await tool.remove_once(s,'known.bin',record,persist)
        self.assertEqual(s.rpc.await_count,1)
        self.assertEqual(record['removal_attempts'],['known.bin'])
        self.assertNotIn('removed_verified',record)

    def test_default_cannot_acquire_native_lease(self):
        with patch.object(tool.host,'NativeOperationGate',side_effect=AssertionError('No live action')):
            self.assertEqual(tool.main([]),0)


if __name__=='__main__':unittest.main(verbosity=2)
