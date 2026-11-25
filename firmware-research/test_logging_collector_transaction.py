import unittest
import struct
import json
import tempfile
from pathlib import Path
from contextlib import nullcontext
from unittest.mock import AsyncMock, patch

import logging_collector_transaction as h
from ble_status import frame


class Provisioning(unittest.IsolatedAsyncioTestCase):
    def session(self):
        return h.Session(None, {}, lambda: None)

    async def test_default_has_no_hardware_and_padding_only_is_ignored(self):
        with patch.object(h.login.read, 'BleakClient', side_effect=AssertionError('Hardware')):
            self.assertEqual(h.main([]), 0)
        original = h.profile.channel_record()
        changed = bytearray(original)
        for p in (1, 2, 3, 83):
            changed[p] ^= 99
        self.assertEqual(h.fields(original), h.fields(bytes(changed)))
        changed[4] ^= 1
        self.assertNotEqual(h.fields(original), h.fields(bytes(changed)))

    async def test_file_gateway_refuses_other_paths_removal_and_unowned_handles(self):
        session = self.session()
        session.once = AsyncMock(side_effect=AssertionError('Transport'))
        for minor, raw in ((2, b'\0\0\1\1\1Settings/a\0'), (2, b'\0\0\1\1\1other\0'),
                           (7, b'\0' + h.profile.COMMAND_PATH.encode() + b'\0'),
                           (11, b'\0\0'), (3, bytes(4)), (4, bytes(8)), (5, bytes(10))):
            with self.subTest(minor=minor), self.assertRaises(RuntimeError):
                await session.file(minor, raw)
        session.once.assert_not_called()
        request = frame(123, b'\0\xaf' + struct.pack('<HHH', 4826, 7, 1) + b'\0')
        with self.assertRaises(RuntimeError):
            session.prepare_request(request)

    async def test_fixed_profile_create_readback_eof_and_all_handles_close(self):
        session = self.session()
        contents, reads, cursor = bytearray(), [], [0]
        handle = b'\x04\0\0\0'

        async def fake(op, raw):
            self.assertEqual(op[0], 4826)
            minor = op[1]
            if minor == 11:
                return 0, handle
            if minor == 13:
                return 1, b''
            if minor in (3, 12):
                return 0, b''
            if minor == 2:
                if raw[1] == 1:
                    cursor[0] = 0
                return 0, handle
            if minor == 5:
                contents.extend(raw[8:])
                return 0, raw[4:8]
            self.assertEqual(minor, 4)
            count = int.from_bytes(raw[4:], 'little')
            part = bytes(contents[cursor[0]:cursor[0] + count])
            cursor[0] += len(part)
            reads.append(count)
            return 0, struct.pack('<I', len(part)) + part

        session.once = fake
        record = {}
        await h.io.create_marker(session, h.profile.build_config(), record, lambda: None)
        self.assertEqual(bytes(contents), h.profile.build_config())
        self.assertTrue(record['marker_verified'])
        self.assertEqual(reads[-1], 1)
        self.assertEqual((session.read_handle, session.write_handle, session.list_handle), (None, None, None))

    async def test_only_one_armed_exact_apply_is_transmitted(self):
        session = self.session()
        session.once = AsyncMock(return_value=(0, b''))
        with self.assertRaises(RuntimeError):
            await session.apply()
        session.mutation_armed = True
        self.assertEqual(await session.apply(), (0, b''))
        with self.assertRaises(RuntimeError):
            await session.apply()
        session.once.assert_awaited_once_with(h.profile.CONTROL, h.profile.arguments(h.profile.APPLY))

    async def test_complete_settings_slices_are_checked_before_accepting_a_record(self):
        session = self.session()
        original = h.workers.records()
        parts = []
        for value, chunks in zip(original, h.inventory.policy.settings.RECORD_CHUNKS):
            at = 0
            for _, width in chunks:
                parts.append((0, value[at:at + width].ljust(40, b'\0')))
                at += width
        session.rpc = AsyncMock(side_effect=parts)
        actual = await h.snapshot(session, original, {}, 'records', lambda: None)
        self.assertEqual(actual, original)
        bad = list(parts)
        bad[-1] = 0, bad[-1][1][:-1] + b'\1'
        session.rpc = AsyncMock(side_effect=bad)
        with self.assertRaises(RuntimeError):
            await h.snapshot(session, original, {}, 'records', lambda: None)


class EntryPoint(unittest.TestCase):
    def test_real_entry_point_initializes_authentication_record_before_any_action(self):
        async def stop_before_auth(record, image):
            self.assertIsInstance(record['blocks'], list)
            self.assertEqual(record['blocks'], [])
            self.assertEqual(record['firmware_actions'], 0)
            raise RuntimeError('fixture stopped before authentication')

        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            plan = folder / 'plan.json'
            plan.write_text('{}')
            with patch.object(h, 'PRIVATE', folder), patch.object(h, 'PLAN', plan), \
                 patch.object(h, 'AUTH', folder / 'auth.json'), patch.object(h, 'MUTATION', folder / 'mutation.json'), \
                 patch.object(h, 'plan_data', return_value={}), patch.object(h, 'installation', return_value=(folder, b'image')), \
                 patch.object(h.login.read, 'NativeOperationGate', return_value=nullcontext()), \
                 patch.object(h.login.read, 'ReadOnlyJobs'), patch.object(h, 'execute', side_effect=stop_before_auth):
                self.assertEqual(h.main(['--execute']), 1)
            result = json.loads((folder / 'result.json').read_bytes())
            self.assertEqual(result['blocks'], [])
            self.assertEqual(result['error'], 'RuntimeError: fixture stopped before authentication')
            self.assertFalse((folder / 'auth.json').exists())
            self.assertFalse((folder / 'mutation.json').exists())


if __name__ == '__main__':
    unittest.main(verbosity=2)
