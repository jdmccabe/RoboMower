"""Real loopback TCP and a fake mower; production LAN validation stays strict."""
import asyncio
from pathlib import Path
import socket
import struct
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

import stock_wifi_version_observer as observer
from ble_status import frame
from wifi_link_probe import FrameStream
import stock_wifi_service_connection as transaction
from test_stock_wifi_service_connection import Peer


def port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


def fake_mower(number, version=observer.EXPECTED_VERSION):
    with socket.create_connection(('127.0.0.1', number), timeout=2) as sock:
        sock.settimeout(2)
        stream, packets = FrameStream(), []
        def receive(count):
            while len(packets) < count:
                chunk = sock.recv(4096)
                if not chunk:
                    raise EOFError('Loopback observer closed early')
                packets.extend(stream.feed(chunk))
            return [packets.pop(0) for _ in range(count)]
        link = 123
        sock.sendall(frame(0, b'\0'+struct.pack('<I', link), 0))
        accepted, protocol = receive(2)
        assert accepted[10:-2] == b'\1\1'+struct.pack('<I', link)
        assert protocol[10:-2] == b'\x08\1'
        sock.sendall(frame(link, b'\x09\1\1', 0))
        request, = receive(1)
        assert request[8] == 1 and request[10:-2] == b'\0\1'+struct.pack('<HHH', 96, 0, 0)
        body = version.encode()+b'\0'
        sock.sendall(frame(link, b'\1\1'+struct.pack('<HHBH', 96, 0, 0, len(body))+body))
        assert sock.recv(1) == b''


class ObserverTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory(dir=observer.PRIVATE)
        self.addCleanup(self.folder.cleanup)
        self.run = Path(self.folder.name)
        self.number = port()
        self.network = {'bind': '127.0.0.1', 'client_ip': '127.0.0.1', 'port': self.number}

    def construct(self, client=None):
        network = dict(self.network)
        if client:
            network['client_ip'] = client
        # Tests alone substitute loopback for RFC1918. The production validator
        # and constructor otherwise run unchanged.
        with patch.object(observer, 'private_ipv4', lambda text: text):
            return observer.VersionObserver(self.run, network)

    async def test_real_loopback_handshake_version_and_closed_listener(self):
        reader = self.construct()
        self.assertFalse(list(self.run.iterdir()))
        await reader.start()
        try:
            await asyncio.to_thread(fake_mower, self.number)
            result = await reader.result()
            self.assertEqual(result['status'], 'WIFI_VERSION_READ_VERIFIED')
            self.assertEqual(result['version'], observer.EXPECTED_VERSION)
            self.assertEqual(result['peer_ip'], '127.0.0.1')
            self.assertLessEqual(result['sent_frames'], 4)
        finally:
            await reader.close()
        self.assertFalse(reader.thread.is_alive())
        with self.assertRaises(OSError):
            socket.create_connection(('127.0.0.1', self.number), timeout=.1)

    async def test_wrong_version_is_not_accepted_and_evidence_is_preserved(self):
        reader = self.construct()
        await reader.start()
        try:
            await asyncio.to_thread(fake_mower, self.number, 'wrong-version')
            with self.assertRaises(RuntimeError):
                await reader.result()
        finally:
            await reader.close()
        saved = (self.run/'version-result.json').read_bytes()
        replacement = self.construct()
        with self.assertRaises(RuntimeError):
            await replacement.start()
        self.assertEqual((self.run/'version-result.json').read_bytes(), saved)
        await replacement.close()

    async def test_wrong_peer_and_stop_close_are_bounded(self):
        with patch.object(observer, 'SERVER_SECONDS', .2):
            reader = self.construct('192.168.20.99')
        await reader.start()
        started = time.monotonic()
        with socket.create_connection(('127.0.0.1', self.number), timeout=2) as rejected:
            rejected.settimeout(2)
            self.assertEqual(await asyncio.to_thread(rejected.recv, 1), b'')
        with self.assertRaises(RuntimeError):
            await reader.result()
        await reader.close()
        self.assertLess(time.monotonic()-started, 3)
        self.assertFalse(reader.thread.is_alive())

    async def test_production_rejects_loopback_and_external_evidence_directories(self):
        with self.assertRaises(ValueError):
            observer.VersionObserver(self.run, self.network)
        with patch.object(observer, 'private_ipv4', lambda text: text):
            with self.assertRaises(RuntimeError):
                observer.VersionObserver(observer.PRIVATE.parent, self.network)
        reader = self.construct()
        await reader.close()
        with self.assertRaises(RuntimeError):
            await reader.start()

    async def test_coupled_transaction_observes_tcp_and_restores_endpoint(self):
        reader = self.construct()
        peer, record = Peer(), {}
        peer.target = transaction.target_endpoint('192.168.20.2', self.number)
        # The fixture maps its simulated RFC1918 destination onto localhost.
        # Production validation is unchanged; this is not a LAN mower test.
        reader.target = peer.target
        exchange = peer.exchange
        client_task = None
        async def deliver(packet, predicate):
            nonlocal client_task
            response = await exchange(packet, predicate)
            if struct.unpack_from('<HH', packet, 12) == transaction.CHECK:
                self.assertIsNone(client_task)
                client_task = asyncio.create_task(asyncio.to_thread(fake_mower, self.number))
            return response
        peer.exchange = deliver
        key = Mock(sign=Mock(return_value=b'\x55'*256))
        try:
            await transaction.check_connection(peer, key, reader, record, lambda: None)
            await client_task
        finally:
            await reader.close()
            if client_task is not None and not client_task.done():
                await client_task
        self.assertEqual(record['status'], 'SERVICE_WIFI_CONNECTION_VERIFIED_CLEAN')
        self.assertEqual(peer.endpoint, transaction.ORIGINAL)
        self.assertEqual(peer.level, 0)
        self.assertEqual(len(record['before_blocks']), 128)
        self.assertEqual(len(record['after_blocks']), 128)
        self.assertFalse(reader.thread.is_alive())


if __name__ == '__main__':
    unittest.main(verbosity=2)
