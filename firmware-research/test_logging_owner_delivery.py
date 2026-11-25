import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import logging_owner_delivery as h
from ble_status import frame


class ReadWait(unittest.IsolatedAsyncioTestCase):
    async def test_only_read_fingerprints_wait_without_changing_packets(self):
        for op, expected in (((5826, 1), 60), ((4826, 5), 10), ((4842, 1), 10), ((4664, 11), 10)):
            packet = frame(5, b'\0\xaf' + op[0].to_bytes(2, 'little') + op[1].to_bytes(2, 'little') + b'\0\0')
            self.assertEqual(h.read_deadline(packet), expected)
        self.assertEqual(h.exchange_source().count('read_deadline(request)'), 1)
        self.assertIn('await self.client.write_gatt_char', h.exchange_source())

    async def test_binding_is_upload_only_and_preserves_image_and_file_checks(self):
        runner = h.adapter()
        self.assertEqual(runner.PRIVATE, h.PRIVATE)
        self.assertIn('current_image_check', runner.upload.__code__.co_names)
        self.assertIn('file_job', runner.upload.__code__.co_names)
        session = SimpleNamespace()
        original = AsyncMock(return_value=session)
        fake = SimpleNamespace(access=SimpleNamespace(linked=original))
        with patch.object(h.install.host, 'adapter', return_value=fake):
            adapted = h.adapter()
        self.assertIs(await adapted.access.linked('client', 'record'), session)
        original.assert_awaited_once_with('client', 'record')
        self.assertIn('read_deadline', session.exchange.__code__.co_names)


if __name__ == '__main__':
    unittest.main()
