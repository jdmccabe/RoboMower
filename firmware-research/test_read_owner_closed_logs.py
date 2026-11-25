"""Public closed-log backup scope, EOF and one-shot handle cleanup; no mower."""
import asyncio
import struct
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock
import read_owner_closed_logs as r

NAME=r.DIRECTORY+'Configs/RoboMowerTelemetry1_12.cbor.gzip'
def session():
    s=r.Session(SimpleNamespace(services=SimpleNamespace(get_characteristic=lambda _:SimpleNamespace(properties=['write']))))
    s.identity_verified=s.image_verified=True;s.selected={NAME};return s

class GuardTests(unittest.TestCase):
    def test_state_preservation_blocks_power_requests(self):
        s=session();s.preserve_state=True
        packet=r.h.frame(s.channel,b'\0\xaf'+struct.pack('<HHH',4674,2,0))
        with self.assertRaises(RuntimeError):s.prepare_request(packet)
    def test_only_selected_owned_logs_can_be_opened_read_only(self):
        s=session();s.check(2,b'\0\1\0\0\0'+NAME.encode()+b'\0')
        for data in (b'\0\0\1\1\1'+NAME.encode()+b'\0',b'\0\1\0\0\0other\0',
                     b'\0\1\0\0\0'+r.DIRECTORY.encode()+b'../map\0'):
            with self.assertRaises(RuntimeError):s.check(2,data)
        s.image_verified=False
        with self.assertRaises(RuntimeError):s.check(2,b'\0\1\0\0\0'+NAME.encode()+b'\0')
    def test_write_delete_unknown_handles_and_oversized_reads_are_denied(self):
        s=session();s.file=b'1234'
        for minor,data in ((5,b'1234'),(8,NAME.encode()),(3,b'nope'),(4,b'1234'+struct.pack('<I',241)),(13,b'nope')):
            with self.subTest(minor=minor),self.assertRaises(RuntimeError):s.check(minor,data)
        s.check(4,b'1234'+struct.pack('<I',240))
    def test_budget_reserves_known_handle_cleanup(self):
        s=session();s.file=b'1234';s.calls=2200
        with self.assertRaises(RuntimeError):s.check(4,b'1234'+struct.pack('<I',1))
        s.check(3,b'1234')
    def test_wire_cannot_send_unarmed_file_call_or_control(self):
        s=session()
        for op,raw in (((4826,4),bytes(8)),((4826,5),b'x'),((4664,4),b'12'),((4842,2),b''),(r.owner.CYCLE,b'\3')):
            packet=r.h.frame(s.channel,b'\0\xaf'+struct.pack('<HHH',*op,len(raw))+raw)
            with self.assertRaises(RuntimeError):s.prepare_request(packet)

class ReadTests(unittest.IsolatedAsyncioTestCase):
    async def test_full_hash_proof_sends_only_hash_getters_and_requires_every_block(self):
        image=bytes(0x200000);calls=[]
        class Peer:
            image_verified=False
            async def rpc(self,op,raw):
                calls.append(op);offset=int(raw[-7:-1],16)
                return struct.pack('<I',32)+r.sha256(image[offset:offset+0x4000]).digest()
        s=Peer();rows=[];await r.fingerprints_without_power(s,image,rows,lambda:None)
        self.assertTrue(s.image_verified);self.assertEqual(len(rows),128)
        self.assertEqual(set(calls),{(5826,1)})
    async def test_uncertain_close_consumes_handle_without_replay(self):
        s=session();s.file=b'1234';s.exchange=AsyncMock(side_effect=TimeoutError())
        with self.assertRaises(TimeoutError):await s.file_rpc(3,b'1234')
        self.assertIsNone(s.file)
        with self.assertRaises(RuntimeError):await s.file_rpc(3,b'1234')
        self.assertEqual(s.exchange.await_count,1)
    async def test_complete_read_requires_exact_bytes_eof_and_close(self):
        calls=[]
        class Peer:
            async def file_rpc(self,minor,data):
                calls.append(minor)
                if minor==2:return 0,b'1234'
                if minor==3:return 0,b''
                return (0,struct.pack('<I',3)+b'abc') if calls.count(4)==1 else (0,bytes(4))
        self.assertEqual(await r.read_file(Peer(),NAME,3),b'abc')
        self.assertEqual(calls,[2,4,4,3])
    async def test_repeated_listing_entry_stops_and_closes(self):
        calls=[];row=struct.pack('<IIBII',3,0,0,0,0)+NAME.encode()+b'\0'
        class Peer:
            async def file_rpc(self,minor,data):
                calls.append(minor)
                return (0,b'1234') if minor==11 else (0,b'') if minor==12 else (0,row)
        with self.assertRaises(RuntimeError):await r.listing(Peer())
        self.assertEqual(calls,[11,13,13,12])

if __name__=='__main__':unittest.main()
