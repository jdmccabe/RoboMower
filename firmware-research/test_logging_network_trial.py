import struct
import unittest
from unittest.mock import AsyncMock, patch

from ble_status import frame
import logging_network_trial as h


class FixedNetworkTrial(unittest.IsolatedAsyncioTestCase):
    async def test_default_is_offline_and_gateway_refuses_direct_network_or_other_channel(self):
        with patch.object(h.provision.login.read, 'BleakClient', side_effect=AssertionError('Hardware')):
            self.assertEqual(h.main([]), 0)
        s = h.Session(None, h.provision.initial_record(), lambda: None)
        for op, raw in ((h.profile.CONNECT, bytes(106)), (h.profile.DISCONNECT, bytes(4)),
                        ((5090, 3), bytes(103)), (h.provision.profile.CONTROL, bytes(8)),
                        ((5612, 1), struct.pack('<I', 9))):
            s.extra = op, raw
            request = frame(123, b'\0\xaf' + struct.pack('<HHH', *op, len(raw)) + raw)
            with self.subTest(op=op), self.assertRaises(RuntimeError):
                s.prepare_request(request)
        raw = struct.pack('<I', 8)
        s.extra = (5612, 1), raw
        packet = frame(123, b'\0\xaf' + struct.pack('<HHH', 5612, 1, len(raw)) + raw)
        s.prepare_request(packet)
        self.assertIsNone(s.extra)
        with self.assertRaises(RuntimeError):
            s.prepare_request(packet)

    async def test_only_fixed_profile_transitions_and_fresh_stationary_readiness(self):
        s = h.Session(None, h.provision.initial_record(), lambda: None)
        s.file = AsyncMock(side_effect=AssertionError('File mutation'))
        original = h.provision.profile.build_config()
        with self.assertRaises(RuntimeError):
            await h.replace_profile(s, original, b'arbitrary', {}, 'bad', lambda: None)
        s.file.assert_not_called()
        good = {(4106, 20): 30, (4586, 2): 2, (4586, 6): 0,
                (5000, 25): 0, (4674, 1): 1, (4664, 0): 2}
        async def reply(op, raw=b''):
            return 0, struct.pack('<I', current[op])
        s.rpc = AsyncMock(side_effect=reply)
        current = dict(good)
        await h.ready(s)
        for op, value in (((4106, 20), 24), ((4586, 2), 3), ((4586, 6), 1),
                          ((5000, 25), 1), ((4674, 1), 2), ((4664, 0), 0)):
            current = dict(good)
            current[op] = value
            with self.subTest(op=op), self.assertRaises(RuntimeError):
                await h.ready(s)


if __name__ == '__main__':
    unittest.main(verbosity=2)
