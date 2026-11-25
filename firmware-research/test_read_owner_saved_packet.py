"""Saved packet diagnosis stays public, immutable and unacknowledged."""
import os
import struct
import unittest

from ble_status import frame
import read_owner_saved_packet as reader
from app.server.test_collector_link import FileSource
from app.server.test_collector_delivery import native_file


class ReadTests(unittest.IsolatedAsyncioTestCase):
    @unittest.skipUnless(os.environ.get('NATIVE_DELIVERY_BUILD'),'Set the exact compiled adapter build path.')
    async def test_actual_compiled_adapter_packet_matches_without_ack_or_file_changes(self):
        from onboard_logger.native_delivery_bridge_vm import BridgeVM
        from app.server.test_collector_delivery import DEVICE,KEY,SERIAL
        expected = {12:native_file(),13:native_file(range(12,24)),14:native_file(range(24,36))}
        vm = BridgeVM(os.environ['NATIVE_DELIVERY_BUILD'],expected,DEVICE,KEY,SERIAL)
        class Session:
            async def rpc(self,op,raw):
                self_outer.assertEqual(op,(4826,4))
                code,body = vm.request('rmld_rpc_get',raw)
                self_outer.assertEqual(code,0); return body
        self_outer = self
        state,raw = await reader.packet(Session())
        decoded = reader.decode_file(raw,lambda device:KEY if device == DEVICE else None)
        self.assertEqual(decoded.raw,expected[12]); self.assertEqual(state[5],0xffffffff)
        self.assertEqual(vm.files,expected); self.assertFalse(vm.handles)

    async def test_complete_saved_packet_is_read_without_advancing_sender_cursor(self):
        source = FileSource({12:native_file()})
        class Session:
            async def rpc(self,op,raw):
                self_outer.assertEqual(op,(4826,4))
                code,body = source(op,raw); self_outer.assertEqual(code,0); return body
        self_outer = self
        state,raw = await reader.packet(Session())
        self.assertEqual(raw,source.packets[0]); self.assertEqual(state[0],3)
        self.assertEqual(source.index,0); self.assertEqual(source.cursor,0xffffffff)

    async def test_empty_and_failed_source_are_distinct(self):
        source = FileSource({})
        class Session:
            async def rpc(self,op,raw): return source(op,raw)[1]
        state,raw = await reader.packet(Session()); self.assertEqual(state[0],4); self.assertIsNone(raw)
        class Failed:
            async def rpc(self,op,raw):return struct.pack('<I9I',36,5,1,0,0,0,0,0,0,0)
        with self.assertRaises(RuntimeError): await reader.packet(Failed())

    async def test_failed_source_is_observed_before_the_exception_without_ack(self):
        observed=[];calls=[]
        class Failed:
            async def rpc(self,op,raw):
                calls.append(op)
                return struct.pack('<I9I',36,5,2,1800,1200,512,1799,0,1,0)
        with self.assertRaises(RuntimeError):await reader.packet(Failed(),observed.append)
        self.assertEqual(observed,[(5,2,1800,1200,512,1799,0,1)])
        self.assertEqual(calls,[(4826,4)])


class GuardTests(unittest.TestCase):
    def test_data_needs_full_image_and_never_allows_ack_login_update_or_motion(self):
        s = reader.PacketSession(None,dict(response=False,fragment_delay_seconds=0))
        def request(op,raw):return frame(s.channel,b'\0\xaf'+struct.pack('<HHH',*op,len(raw))+raw)
        raw = struct.pack('<2I',reader.TOKEN,240<<16)
        with self.assertRaises(RuntimeError):s.prepare_request(request(reader.GET,raw))
        s.identity_verified = s.image_verified = True
        self.assertTrue(s.prepare_request(request(reader.GET,raw)))
        for op,raw in (((4826,5),struct.pack('<II',reader.TOKEN,140)+bytes(140)),((4664,4),b'12'),
                       ((4842,1),bytes(196)),((5130,8),b'\3'),((4586,4),b'')):
            with self.assertRaises(RuntimeError):s.prepare_request(request(op,raw))


if __name__ == '__main__': unittest.main()
