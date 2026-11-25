import struct
import unittest
from unittest.mock import AsyncMock, patch

import logging_network_trace as h
from ble_status import frame


class LifetimeTrace(unittest.IsolatedAsyncioTestCase):
    async def test_trace_disable_runs_after_a_failed_connect_measurement(self):
        s = h.Session(None, h.h.provision.initial_record(), lambda: None)
        s.rpc = AsyncMock(side_effect=[(0, bytes(4)), (0, b''), (0, b'')])
        record = {}
        with patch.object(h, 'base_program', side_effect=RuntimeError('measurement stopped')), patch.object(h, 'save'):
            with self.assertRaises(RuntimeError):
                await h.traced_program(s, b'profile', 'connect', record, lambda: None)
        self.assertTrue(record['native_log_disable_acknowledged'])
        self.assertEqual(s.rpc.await_args_list[-1].args, (h.logs.CONTROL, b'\0'))

    async def test_only_one_log_pair_is_allowed_and_default_does_not_contact_hardware(self):
        s = h.Session(None, h.h.provision.initial_record(), lambda: None)
        packet = lambda value: frame(123, b'\0\xaf' + struct.pack('<HHH', *h.logs.CONTROL, 1) + value)
        with self.assertRaises(RuntimeError):
            s.prepare_request(packet(b'\0'))
        s.prepare_request(packet(b'\1'))
        with self.assertRaises(RuntimeError):
            s.prepare_request(packet(b'\1'))
        s.prepare_request(packet(b'\0'))
        with patch.object(h.h.provision.login.read, 'BleakClient', side_effect=AssertionError('Hardware')):
            self.assertEqual(h.main([]), 0)


if __name__ == '__main__':
    unittest.main(verbosity=2)
