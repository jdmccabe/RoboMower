"""Flow control, immutable-prefix and no-control checks; no physical device."""
import asyncio
from hashlib import sha256
import json
import struct
import unittest
from unittest.mock import AsyncMock,patch

from ble_status import frame
import native_delivery_ble_complete as ble
from native_delivery_wifi_upload import PrefixFiles,complete_files
from test_native_delivery_wifi_upload import AppendFiles
from test_owner_package_transfer import files


class FileTests(unittest.IsolatedAsyncioTestCase):
    async def test_small_write_frames_and_large_read_frames_complete_every_byte(self):
        expected = files(); name = next(iter(expected)); prefix = 188000
        gate = PrefixFiles(expected,name,prefix)
        native = AppendFiles(); native.data[name] = bytearray(expected[name][:prefix])
        counts = {'write':[],'read':[]}
        async def rpc(op,data):
            if op in ((4826,4),(4826,5)):
                counts['write' if op[1] == 5 else 'read'].append(int.from_bytes(data[4:8],'little'))
            return await native.rpc(op,data)
        report = await complete_files(gate,rpc,AsyncMock(),write_maximum=240)
        self.assertEqual({name:bytes(raw) for name,raw in native.data.items()},expected)
        self.assertLessEqual(max(counts['write']),240)
        self.assertEqual(max(counts['read']),1000)
        self.assertTrue(all(row['verified'] and row['closed'] for row in report['files']))

    async def test_fresh_complete_prefix_hash_and_second_stat_are_required(self):
        expected = files(); name = next(iter(expected)); payload = expected[name]
        size = 189000
        stat = b'\0'+struct.pack('<3I',size,0,0)+name.encode()+b'\0'
        digest = struct.pack('<I',32)+sha256(payload[:size]).digest()
        for replies in ((stat,digest,stat),(stat,digest,stat[:-1]+b'x'),(stat,bytes(36),stat)):
            session = AsyncMock(); session.rpc.side_effect = replies
            gate = PrefixFiles(expected,name,136000); record = {}
            if replies == (stat,digest,stat):
                await ble.verify_prefix(session,gate,dict(payload=payload),record,lambda:None)
                self.assertEqual(gate.prefix,size)
                self.assertEqual(record['fresh_prefix']['sha256'],digest[4:].hex())
            else:
                with self.assertRaises(RuntimeError):
                    await ble.verify_prefix(session,gate,dict(payload=payload),record,lambda:None)
                self.assertEqual(gate.prefix,136000)

    async def test_flow_control_uses_att_ack_or_paces_every_fragment_and_ignores_stale_reply(self):
        for properties in (['write','write-without-response'],['write-without-response']):
            gate = PrefixFiles(files(),next(iter(files())),136000)
            flow = ble.flow_control(properties)
            session = ble.FileSession(None,gate,flow)
            session.identity_verified = session.image_verified = True
            session.channel = 1
            writes = []; buffer = bytearray()
            class Client:
                async def write_gatt_char(self,uuid,data,response):
                    writes.append((bytes(data),response)); buffer.extend(data)
                    if len(buffer) < 4 or len(buffer) < int.from_bytes(buffer[2:4],'little')+4: return
                    packet = bytes(buffer); buffer.clear()
                    op = struct.unpack_from('<HH',packet,12)
                    for tid,body in ((0,b'old'),(packet[11],b'')):
                        session.receive(None,frame(1,b'\1'+bytes((tid,))+struct.pack('<HHBH',*op,0,len(body))+body))
            session.client = Client()
            with patch.object(ble.asyncio,'sleep',AsyncMock()) as sleep:
                self.assertEqual(await session.rpc((4674,2)),b'')
                self.assertEqual(sleep.await_count,0 if flow['response'] else len(writes))
            self.assertTrue(all(len(data) <= 17 and response == flow['response'] for data,response in writes))
            self.assertEqual(session.report['received_chunks'],[])
            self.assertNotIn('payload_hex',json.dumps(session.report))
            self.assertTrue(session.report['sent_packets'][-1]['acknowledged'])

    async def test_uncertain_paced_write_is_not_replayed(self):
        expected = files(); name = next(iter(expected))
        gate = PrefixFiles(expected,name,136000)
        native = AppendFiles(fault='write_reply_lost'); native.data[name] = bytearray(expected[name][:136000])
        with self.assertRaises(TimeoutError):
            await complete_files(gate,native.rpc,AsyncMock(),write_maximum=240)
        self.assertEqual(native.calls[(4826,5)],1)
        self.assertEqual(len(native.data[name]),136240)
        self.assertFalse(native.handles or gate.verified)


class GuardTests(unittest.TestCase):
    def test_only_exact_pending_public_file_call_after_full_image_is_permitted(self):
        expected = files(); name = next(iter(expected)); gate = PrefixFiles(expected,name,136000)
        s = ble.FileSession(None,gate,ble.flow_control(['write']))
        request = frame(s.channel,b'\0\xaf'+struct.pack('<HHH',4826,26,0))
        gate.begin((4826,26),b'')
        with self.assertRaises(RuntimeError): s.prepare_request(request)
        s.identity_verified = s.image_verified = True
        self.assertTrue(s.prepare_request(request))
        gate.complete(0,struct.pack('<I',1000))
        with self.assertRaises(RuntimeError): s.prepare_request(request)
        for op,data in (((4664,4),b'12'),((4664,11),b'key'),((4842,1),bytes(196)),
                        ((4842,2),b''),((5130,8),b'\3'),((4586,4),b'')):
            request = frame(s.channel,b'\0\xaf'+struct.pack('<HHH',*op,len(data))+data)
            with self.assertRaises(RuntimeError): s.prepare_request(request)

    def test_unknown_characteristic_is_not_guessed(self):
        with self.assertRaises(RuntimeError): ble.flow_control(['read','notify'])


if __name__ == '__main__': unittest.main()
