"""Actual loopback public identity exchange; no Windows firewall or mower."""
import asyncio
import io
import ipaddress
import json
from pathlib import Path
import socket
import struct
import tempfile
import unittest
from unittest.mock import AsyncMock,Mock,patch

from ble_status import frame
from wifi_link_probe import FrameStream
import paused_wifi_identity_observer as observer
from paused_wifi_service_connection import protocol
from test_paused_wifi_connection import Peer


def port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));return sock.getsockname()[1]


def fake_mower(number,version=observer.EXPECTED_VERSION,serial=observer.SERIAL):
    with socket.create_connection(('127.0.0.1',number),timeout=2) as sock:
        sock.settimeout(2);stream,packets=FrameStream(),[]
        def receive(count):
            while len(packets)<count:
                chunk=sock.recv(4096)
                if not chunk:raise EOFError('Identity observer closed early')
                packets.extend(stream.feed(chunk))
            return [packets.pop(0) for _ in range(count)]
        link=123
        sock.sendall(frame(0,b'\0'+struct.pack('<I',link),0));accepted,selection=receive(2)
        assert accepted[10:-2]==b'\1\1'+struct.pack('<I',link) and selection[10:-2]==b'\x08\1'
        sock.sendall(frame(0,b'\x1c'+struct.pack('<I',link),0))
        limit,=receive(1);assert limit[10:-2]==b'\x1d'+struct.pack('<II',link,2048)
        sock.sendall(frame(link,b'\x09\1\1',0))
        request,=receive(1);assert request[10:-2]==b'\0\1'+struct.pack('<HHH',96,0,0)
        body=version.encode()+b'\0'
        sock.sendall(frame(link,b'\1\1'+struct.pack('<HHBH',96,0,0,len(body))+body))
        if version!=observer.EXPECTED_VERSION:
            assert sock.recv(1)==b'';return
        request,=receive(1);assert request[10:-2]==b'\0\2'+struct.pack('<HHH',4698,10,0)
        sock.sendall(frame(link,b'\1\2'+struct.pack('<HHBH',4698,10,0,4)+struct.pack('<I',serial)))
        assert sock.recv(1)==b''


class IdentityTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=observer.PRIVATE);self.addCleanup(self.temp.cleanup)
        self.run=Path(self.temp.name);self.number=port()
        self.config={'bind':'127.0.0.1','client_network':'127.0.0.0/24','port':self.number}

    def construct(self):
        with patch.object(observer,'private_ipv4',lambda value:value):
            return observer.IdentityObserver(self.run,self.config)

    async def test_loopback_version_serial_peer_and_closed_listener(self):
        reader=self.construct();self.assertFalse(list(self.run.iterdir()))
        await reader.start()
        try:
            await asyncio.to_thread(fake_mower,self.number)
            result=await reader.result()
        finally:await reader.close()
        self.assertEqual(result['serial_number'],observer.SERIAL)
        self.assertEqual(result['peer_ip'],'127.0.0.1')
        self.assertEqual(result['sent_frames'],5)
        self.assertLessEqual(result['sent_bytes'],512)
        self.assertFalse(reader.thread.is_alive())
        sent=FrameStream().feed((self.run/'version-tx.bin').read_bytes())
        self.assertEqual([struct.unpack_from('<HH',p,12) for p in sent if p[8]==1],[(96,0),(4698,10)])
        with self.assertRaises(OSError):socket.create_connection(('127.0.0.1',self.number),timeout=.1)

    async def test_wrong_serial_closes_and_cannot_overwrite_evidence(self):
        reader=self.construct();await reader.start()
        try:
            await asyncio.to_thread(fake_mower,self.number,observer.EXPECTED_VERSION,observer.SERIAL+1)
            with self.assertRaises(RuntimeError):await reader.result()
        finally:await reader.close()
        saved=(self.run/'version-result.json').read_bytes()
        replacement=self.construct()
        with self.assertRaises(RuntimeError):await replacement.start()
        self.assertEqual((self.run/'version-result.json').read_bytes(),saved)
        await replacement.close()

    async def test_wrong_version_never_requests_serial(self):
        reader=self.construct();await reader.start()
        try:
            await asyncio.to_thread(fake_mower,self.number,'wrong-version')
            with self.assertRaises(RuntimeError):await reader.result()
        finally:await reader.close()
        sent=FrameStream().feed((self.run/'version-tx.bin').read_bytes())
        self.assertEqual([struct.unpack_from('<HH',p,12) for p in sent if p[8]==1],[(96,0)])

    async def test_subnet_filter_and_stop_are_bounded(self):
        with patch.object(observer,'SERVER_SECONDS',.2):reader=self.construct()
        reader.server.subnet=ipaddress.IPv4Network('192.168.20.0/24') # fixture-only wrong source network
        await reader.start()
        with socket.create_connection(('127.0.0.1',self.number),timeout=2) as sock:
            sock.settimeout(2);self.assertEqual(await asyncio.to_thread(sock.recv,1),b'')
        with self.assertRaises(RuntimeError):await reader.result()
        await reader.close();self.assertFalse(reader.thread.is_alive())

    async def test_coupled_paused_transaction_observes_public_identity(self):
        reader=self.construct();peer,record=Peer(),{}
        peer.values[(4586,2)]=5
        peer.target=protocol.target_endpoint('192.168.20.2',self.number);reader.target=peer.target
        exchange=peer.exchange;task=None
        async def deliver(packet,predicate):
            nonlocal task
            response=await exchange(packet,predicate)
            if struct.unpack_from('<HH',packet,12)==protocol.CHECK:
                self.assertIsNone(task);task=asyncio.create_task(asyncio.to_thread(fake_mower,self.number))
            return response
        peer.exchange=deliver
        try:
            await protocol.check_connection(peer,Mock(sign=Mock(return_value=b'\x55'*256)),reader,record,lambda:None)
            await task
        finally:
            await reader.close()
            if task is not None and not task.done():await task
        self.assertEqual(record['status'],'SERVICE_WIFI_CONNECTION_VERIFIED_CLEAN')
        self.assertEqual(record['lan_result']['serial_number'],observer.SERIAL)
        self.assertEqual(peer.endpoint,protocol.ORIGINAL);self.assertEqual(peer.level,0)
        self.assertEqual(len(record['before_blocks']),128);self.assertEqual(len(record['after_blocks']),128)

    async def test_full_launcher_keeps_all_three_complete_image_checks(self):
        from paused_wifi_service_probe import host
        peer,record,task=Peer(),{},None
        peer.values[(4586,2)]=5
        async def identity(*args,**kwargs):await protocol.identity_again(peer,protocol.SERIAL)
        peer.read_status=AsyncMock(side_effect=identity)
        peer.close_link=AsyncMock() # Link-control framing is separate from the native RPC budget.
        client=Mock(start_notify=AsyncMock(),stop_notify=AsyncMock())
        context=Mock(__aenter__=AsyncMock(return_value=client),__aexit__=AsyncMock(return_value=False))
        firewall=Mock(start=AsyncMock(),close=AsyncMock())
        def session(_client,target):peer.target=target;return peer
        def listener(run,config):
            # Only this fixture maps the prepared RFC1918 endpoint to localhost.
            with patch.object(observer,'private_ipv4',lambda value:value):
                reader=observer.IdentityObserver(run,self.config)
            reader.target=protocol.target_endpoint(config['bind'],config['port'])
            return reader
        exchange=peer.exchange
        async def deliver(packet,predicate):
            nonlocal task
            response=await exchange(packet,predicate)
            if struct.unpack_from('<HH',packet,12)==protocol.CHECK:
                self.assertIsNone(task);task=asyncio.create_task(asyncio.to_thread(fake_mower,self.number))
            return response
        peer.exchange=deliver
        config={'bind':'192.168.20.2','client_network':'192.168.20.0/24','port':self.number}
        try:
            with patch.object(host,'address',return_value='00:00:00:00:00:01'), \
                 patch.object(host,'BleakClient',return_value=context), \
                 patch.object(host,'ConnectionSession',side_effect=session), \
                 patch.object(host,'ScopedFirewall',return_value=firewall), \
                 patch.object(host,'VersionObserver',side_effect=listener), \
                 patch.object(host,'service_key',return_value=Mock(sign=Mock(return_value=b'\x55'*256))):
                await host.probe(self.run,{'network':config},record)
            await task
        except BaseException as error:
            error.add_note('Full launcher RPC count='+str(sum(peer.counts.values()))+
                           '; transaction cleanup='+json.dumps(record.get('transaction',{}).get('cleanup_errors')))
            raise
        finally:
            if task is not None and not task.done():await task
        self.assertEqual(record['status'],'SERVICE_VERSION_PROBE_VERIFIED_CLEAN')
        self.assertEqual(len(record['firewall_preflight_blocks']),128)
        self.assertEqual(len(record['transaction']['before_blocks']),128)
        self.assertEqual(len(record['transaction']['after_blocks']),128)
        self.assertGreater(sum(peer.counts.values()),450)
        self.assertLessEqual(sum(peer.counts.values()),600)

    async def test_production_rejects_loopback_external_directories_and_bad_subnets(self):
        with self.assertRaises(ValueError):observer.IdentityObserver(self.run,self.config)
        for subnet in ('192.168.20.1/24','192.168.21.0/24','0.0.0.0/0','192.168.0.0/15'):
            with self.assertRaises((ValueError,RuntimeError)):
                observer.network('192.168.20.2',subnet,50000)
        with patch.object(observer,'private_ipv4',lambda value:value):
            with self.assertRaises(RuntimeError):observer.IdentityObserver(observer.PRIVATE.parent,self.config)


class WireScopeTests(unittest.TestCase):
    def test_no_auth_or_file_command_can_use_the_identity_wire(self):
        wire=observer.IdentityWire(Mock(),Mock(),0,io.BytesIO(),io.BytesIO())
        with self.assertRaises(RuntimeError):wire.identity(4664,0)
        with self.assertRaises(RuntimeError):wire.rpc(4826,2,b'')
        self.assertEqual(wire.requests,0);self.assertEqual(wire.tx,0)


if __name__=='__main__':unittest.main(verbosity=2)
