"""Frame demultiplexing and early-link sequencing; no physical BLE client."""
import asyncio
import types
import unittest
from unittest.mock import patch

from ble_status import frame
import early_protocol_logging as host


class Routing(unittest.TestCase):
    def session(self, client, channel):
        return types.SimpleNamespace(client=client, channel=channel, queue=asyncio.Queue())

    def test_fragmented_and_coalesced_frames_keep_their_own_logical_channel(self):
        client = object()
        hub = host.MainLinks(client)
        first, second = self.session(client, 12), self.session(client, 13)
        hub.register(first)
        hub.register(second)
        a, b = frame(12, b'\1hello'), frame(13, b'\1world')
        hub.receive(None, a[:8])
        self.assertTrue(first.queue.empty())
        hub.receive(None, a[8:]+b)
        self.assertEqual(first.queue.get_nowait(), a)
        self.assertEqual(second.queue.get_nowait(), b)

    def test_delayed_connect_response_is_routed_by_assigned_channel(self):
        client = object()
        hub = host.MainLinks(client)
        old, current = self.session(client, 12), self.session(client, 13)
        hub.register(old)
        hub.register(current)
        reply = frame(0, b'\x15'+(12).to_bytes(4, 'little'), linked=0)
        hub.receive(None, reply)
        self.assertEqual(old.queue.get_nowait(), reply)
        self.assertTrue(current.queue.empty())

    def test_foreign_or_reused_session_cannot_replace_an_owned_channel(self):
        client = object()
        hub = host.MainLinks(client)
        hub.register(self.session(client, 12))
        for invalid in (self.session(object(), 13), self.session(client, 12)):
            with self.assertRaises(RuntimeError):
                hub.register(invalid)

    def test_wrong_owner_or_version_is_refused_before_logging(self):
        good = [dict(result=0, text=host.read.VERSION), dict(result=0, value=host.read.SERIAL,
                payload_hex=host.read.SERIAL.to_bytes(4, 'little').hex())]
        host.identity(types.SimpleNamespace(report={'queries': good}))
        for bad in ([dict(result=0, text='other'), good[1]], [good[0], dict(result=0, value=1, payload_hex='00000000')]):
            with self.assertRaises(RuntimeError):
                host.identity(types.SimpleNamespace(report={'queries': bad}))

    def test_default_is_offline_and_retains_the_existing_control_scope(self):
        with patch.object(host.read, 'BleakClient', side_effect=AssertionError('Native I/O')):
            self.assertEqual(host.main([]), 0)
        self.assertIs(host.TimedStream.control.__globals__['logs'].StreamSession, host.logs.StreamSession)


if __name__ == '__main__':
    unittest.main(verbosity=2)
