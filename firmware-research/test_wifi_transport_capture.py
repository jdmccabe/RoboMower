"""Loopback-only checks for the passive recorder and its address boundary."""
from datetime import datetime, timezone
from pathlib import Path
import socket
import threading
import unittest

from wifi_transport_capture import RawServer, private_ipv4

ROOT = Path(__file__).resolve().parent / "private/wireless-update-20261024"


class CaptureTests(unittest.TestCase):
    def test_only_canonical_rfc1918_addresses(self):
        for address in ("10.0.0.1", "172.16.0.1", "172.31.255.254", "192.168.1.20"):
            self.assertEqual(private_ipv4(address), address)
        for address in ("127.0.0.1", "8.8.8.8", "172.32.0.1", "192.168.1.20.evil", "010.0.0.1"):
            with self.assertRaises(ValueError):
                private_ipv4(address)

    def exercise(self, payload):
        run = ROOT / ("loopback-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))
        run.mkdir()
        server = RawServer(run, "127.0.0.1", 0, client_ip="127.0.0.1", seconds=5)
        worker = threading.Thread(target=server.serve)
        worker.start()
        self.assertTrue(server.ready.wait(2))
        self.assertIsNone(server.error)
        try:
            with socket.create_connection(("127.0.0.1", server.port), timeout=2) as client:
                client.sendall(payload[:5])
                client.sendall(payload[5:])
                client.shutdown(socket.SHUT_WR)
                try:
                    reply = client.recv(1)
                except ConnectionResetError:
                    reply = b""
                self.assertEqual(reply, b"", "Passive recorder transmitted application data")
        finally:
            server.stop.set()
            worker.join(3)
        self.assertFalse(worker.is_alive())
        self.assertIsNone(server.error)
        return (run / "request-1.bin").read_bytes()

    def test_fragmented_bytes_are_saved_without_a_reply(self):
        payload = b"\x02\xfdtest-local-protocol\x03"
        self.assertEqual(self.exercise(payload), payload)

    def test_received_data_is_bounded(self):
        payload = bytes(range(256)) * 300
        self.assertEqual(self.exercise(payload), payload[:65536])


if __name__ == "__main__":
    unittest.main(verbosity=2)
