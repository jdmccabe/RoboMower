"""Offline rollback and TLS rejection tests; never touches mower or external network."""
import asyncio
import socket
import ssl
import tempfile
import threading
import unittest
from pathlib import Path
from ble_tls_trust_test import TrustServer, TrustSession, ORIGINAL, TARGET


class FakeSession(TrustSession):
    def __init__(self, fail_check=False, lost_ack=False):
        self.report = {}
        self.host = ORIGINAL
        self.fail_check = fail_check
        self.lost_ack = lost_ack
        self.writes = []
        self.checks = 0

    async def authenticate_service(self, key):
        pass

    async def service(self, major, minor, data=b''):
        if (major, minor) == (5296, 5):
            return self.host
        if (major, minor) == (5296, 4):
            self.host = data
            self.writes.append(data)
            if data == self.target and self.lost_ack:
                raise TimeoutError('write acknowledgement lost')
        return b'\0'

    async def request(self, *args):
        return b'\0'

    async def check(self, pin):
        self.checks += 1
        if self.fail_check:
            raise RuntimeError('operator check failed')


class Tests(unittest.TestCase):
    def test_tunnel_target_is_restored(self):
        with tempfile.TemporaryDirectory() as tmp:
            session = FakeSession(fail_check=True)
            session.target = b'unit-test.trycloudflare.com'.ljust(100, b'\0') + b'\xbb\x01'
            with self.assertRaises(RuntimeError):
                asyncio.run(session.experiment(None, 0, Path(tmp)))
            self.assertEqual(session.writes, [session.target, ORIGINAL])
            self.assertTrue(session.report['endpoint_restored'])

    def test_rollback_success_and_failures(self):
        for fail_check, lost_ack in ((False, False), (True, False), (False, True)):
            with self.subTest(fail_check=fail_check, lost_ack=lost_ack), tempfile.TemporaryDirectory() as tmp:
                session = FakeSession(fail_check, lost_ack)
                try:
                    asyncio.run(session.experiment(None, 0, Path(tmp)))
                except (RuntimeError, TimeoutError):
                    self.assertTrue(fail_check or lost_ack)
                self.assertEqual(session.host, ORIGINAL)
                self.assertEqual(session.writes, [TARGET, ORIGINAL])
                self.assertLessEqual(session.checks, 1)
                self.assertTrue(session.report['endpoint_restored'])

    def test_unexpected_host_not_overwritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            session = FakeSession()
            session.host = b'unexpected'
            with self.assertRaises(RuntimeError):
                asyncio.run(session.experiment(None, 0, Path(tmp)))
            self.assertEqual(session.writes, [])

    def test_tls_reject_and_accept_are_distinguished(self):
        with tempfile.TemporaryDirectory() as tmp:
            server = TrustServer(Path(tmp), '127.0.0.1', bind='127.0.0.1', port=0)
            worker = threading.Thread(target=server.serve)
            worker.start()
            self.assertTrue(server.ready.wait(10))
            try:
                with self.assertRaises(ssl.SSLCertVerificationError):
                    with socket.create_connection(('127.0.0.1', server.port), timeout=5) as sock:
                        ssl.create_default_context().wrap_socket(sock, server_hostname='127.0.0.1')
                context = ssl.create_default_context(cafile=str(Path(tmp) / 'test-cert.pem'))
                with socket.create_connection(('127.0.0.1', server.port), timeout=5) as sock:
                    with context.wrap_socket(sock, server_hostname='127.0.0.1') as tls:
                        tls.sendall(b'GET /diagnostic HTTP/1.1\r\nHost: local\r\n\r\n')
                        self.assertIn(b'503 Service Unavailable', tls.recv(2048))
            finally:
                server.stop.set()
                worker.join(15)
            self.assertTrue(any(e['event'] == 'tls_or_socket_error' for e in server.events))
            self.assertTrue(any(e['event'] == 'tls_accepted' for e in server.events))
            self.assertFalse((Path(tmp) / 'test-key.pem').exists())


if __name__ == '__main__':
    unittest.main()
