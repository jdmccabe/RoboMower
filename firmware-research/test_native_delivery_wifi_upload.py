"""Retained-prefix completion, no-overwrite and no-replay tests offline."""
import struct
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock,MagicMock,patch

import native_delivery_wifi_upload as wifi
from test_owner_package_transfer import MemoryFiles,files
from app.server.test_collector_link import NativePeer


class AppendFiles(MemoryFiles):
    async def rpc(self,op,raw):
        if op == (4826,2) and raw.startswith(b'\0\0\1\0\0'):
            name = raw[5:-1].decode()
            assert name in self.data
            self.calls[op] += 1
            handle = self.handle(); self.handles[handle] = [name,'write',len(self.data[name])]
            return 0,handle
        return await super().rpc(op,raw)


class CompletionTests(unittest.IsolatedAsyncioTestCase):
    async def test_only_missing_tail_is_appended_and_all_four_complete_files_are_read_back(self):
        expected = files(); first = next(iter(expected)); prefix = 136000
        gate = wifi.PrefixFiles(expected,first,prefix)
        native = AppendFiles(); native.data[first] = bytearray(expected[first][:prefix])
        verified = AsyncMock()
        report = await wifi.complete_files(gate,native.rpc,verified)
        verified.assert_awaited_once()
        self.assertEqual({name:bytes(raw) for name,raw in native.data.items()},expected)
        self.assertTrue(all(row['verified'] and row['closed'] for row in report['files']))
        self.assertFalse(native.handles or native.listings)

    async def test_bad_fresh_prefix_stops_before_any_open_or_write(self):
        expected = files(); first = next(iter(expected)); gate = wifi.PrefixFiles(expected,first,136000)
        native = AppendFiles(); native.data[first] = bytearray(expected[first][:136000])
        with self.assertRaises(ValueError):
            await wifi.complete_files(gate,native.rpc,AsyncMock(side_effect=ValueError('prefix changed')))
        self.assertEqual(native.calls[(4826,2)],0)
        self.assertEqual(native.calls[(4826,5)],0)

    async def test_uncertain_append_write_is_not_replayed_and_known_handle_is_closed(self):
        expected = files(); first = next(iter(expected)); gate = wifi.PrefixFiles(expected,first,136000)
        native = AppendFiles(fault='write_reply_lost'); native.data[first] = bytearray(expected[first][:136000])
        with self.assertRaises(TimeoutError): await wifi.complete_files(gate,native.rpc,AsyncMock())
        self.assertEqual(native.calls[(4826,5)],1)
        self.assertFalse(native.handles or gate.verified)

    async def test_append_requires_verified_prefix_and_truncate_is_always_refused(self):
        expected = files(); first = next(iter(expected)); gate = wifi.PrefixFiles(expected,first,136000)
        for raw in (b'\0\0\1\0\0',b'\0\0\1\1\1'):
            with self.assertRaises(ValueError): gate.begin((4826,2),raw+first.encode()+b'\0')


class LinkTests(unittest.TestCase):
    def test_probe_path_never_opens_or_writes_package_files(self):
        expected = files(); first = next(iter(expected))
        item = dict(files=expected,name=first,before=bytes(0x200000))
        native = MagicMock(sent=0,received=0,requests=0,control_metadata=[],last_received_metadata=None,remote_rpc_rejections=[])
        socket = MagicMock()
        socket.__enter__.return_value = socket
        connection = MagicMock(); connection.__enter__.return_value = connection
        socket.accept.return_value = (connection,('192.168.50.20',1234))
        with tempfile.TemporaryDirectory() as directory,patch.object(wifi.socket,'socket',return_value=socket),\
             patch.object(wifi,'FileLink',return_value=native),patch.object(wifi,'readiness',return_value={}),\
             patch.object(wifi,'copy',side_effect=AssertionError('No file access')):
            record = dict(file_rpc=[])
            wifi.run_live(Path(directory),record,item,136000,probe_only=True)
        self.assertEqual(record['status'],'PUBLIC_WIFI_IMAGE_READINESS_VERIFIED_NO_FILE_ACCESS')
        self.assertEqual(record['transfer']['requests'],0)
        native.close.assert_called_once()

    def test_fragmented_public_link_verifies_full_image_before_exact_pending_write(self):
        expected = files(); first = next(iter(expected)); gate = wifi.PrefixFiles(expected,first,136000)
        image = bytes(range(256))*8192
        peer = NativePeer(image,lambda op,raw:(0,raw[4:8]))
        link = wifi.FileLink(peer,gate,[])
        link.handshake(); link.verify(peer.serial,image)
        gate.maximum = 1000; gate.prefix_verified = True
        gate.begin((4826,2),b'\0\0\1\0\0'+first.encode()+b'\0'); gate.complete(0,b'FILE')
        raw = b'FILE'+struct.pack('<I',3)+expected[first][136000:136003]
        gate.begin((4826,5),raw)
        self.assertEqual(link._rpc(4826,5,raw),(0,struct.pack('<I',3)))
        gate.complete(0,struct.pack('<I',3))
        for op,data in (((4826,5),raw),((4664,4),b'12'),((4842,1),bytes(196)),((5130,8),b'\3')):
            with self.assertRaises(ValueError): link._rpc(*op,data)
        self.assertFalse(any(op[0] in (4664,4842,5130) and op != (4664,0) for op,_ in peer.operations))
        link.close(); self.assertTrue(peer.closed)


if __name__=='__main__': unittest.main()
