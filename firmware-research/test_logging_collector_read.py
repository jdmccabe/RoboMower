import struct
import unittest
from unittest.mock import AsyncMock, patch

import logging_collector_read as h
from ble_status import frame


class ReadOnly(unittest.IsolatedAsyncioTestCase):
    async def test_default_contacts_no_hardware(self):
        with patch.object(h.provision.login.read, 'BleakClient', side_effect=AssertionError('Hardware')):
            self.assertEqual(h.main([]), 0)

    async def test_owned_open_is_read_only_and_control_cannot_be_armed(self):
        s = h.Session(None, h.provision.initial_record(), lambda: None)
        s.once = AsyncMock(return_value=(0, b'\x08\0\0\0'))
        name = h.provision.LOG_DIRECTORY + h.provision.profile.BASE_PATH.decode() + '_1.cbor.gzip'
        self.assertEqual(await s.file(2, b'\0\1\0\0\0' + name.encode() + b'\0'), (0, b'\x08\0\0\0'))
        self.assertEqual(s.read_handle, b'\x08\0\0\0')
        for minor in (5, 7, 8):
            with self.assertRaises(RuntimeError):
                await s.file(minor, b'\0')
        s.read_handle = None
        for raw in (b'\0\0\1\1\1' + name.encode() + b'\0', b'\0\1\0\0\0Settings/a\0'):
            with self.assertRaises(RuntimeError):
                await s.file(2, raw)
        data = h.provision.profile.arguments(1)
        s.extra = h.provision.profile.CONTROL, data
        request = frame(123, b'\0\xaf' + struct.pack('<HHH', *h.provision.profile.CONTROL, len(data)) + data)
        with self.assertRaises(RuntimeError):
            s.prepare_request(request)

    async def test_listing_always_closes_and_rejects_an_unrelated_path(self):
        handle = b'\x08\0\0\0'
        path = h.provision.LOG_DIRECTORY + h.provision.profile.BASE_PATH.decode() + '_1.cbor.gzip'
        entry = struct.pack('<IIBII', 500, 0, 0, 0, 0) + path.encode() + b'\0'
        s = type('Fixture', (), {})()
        s.file = AsyncMock(side_effect=[(0, handle), (0, entry), (1, b''), (0, b'')])
        self.assertEqual(await h.listing(s), {path: (500, 0, 0, 0, 0)})
        self.assertEqual(s.file.await_args_list[-1].args, (12, handle))
        entry = struct.pack('<IIBII', 500, 0, 0, 0, 0) + b'other/a\0'
        s.file = AsyncMock(side_effect=[(0, handle), (0, entry), (0, b'')])
        with self.assertRaises(RuntimeError):
            await h.listing(s)
        self.assertEqual(s.file.await_args_list[-1].args, (12, handle))
