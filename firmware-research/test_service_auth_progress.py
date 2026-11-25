"""Progress is durable before calls, redacted and behavior-preserving."""
from copy import deepcopy
import json
import struct
import unittest

from service_auth_progress import session_with_progress


class Progress(unittest.IsolatedAsyncioTestCase):
    async def test_private_bytes_are_never_recorded_and_calls_are_unchanged(self):
        secret = b'private-challenge-or-signature'
        calls, snapshots, record = [], [], {}

        class Parent:
            async def service(self, major, minor, data=b''):
                calls.append((major, minor, data))
                self.assert_started = snapshots[-1]['service_auth_progress'][-1]['response_known'] is False
                return struct.pack('<4I', 1, 9, 3, 4) if minor == 22 else secret

        session = session_with_progress(Parent, record, lambda: snapshots.append(deepcopy(record)))()
        self.assertEqual(await session.service(4664, 10, secret), secret)
        self.assertTrue(session.assert_started)
        await session.service(4664, 22)
        self.assertEqual(calls, [(4664, 10, secret), (4664, 22, b'')])
        self.assertNotIn(secret.decode(), json.dumps(snapshots))
        self.assertEqual(record['service_auth_progress'][1]['remaining_service_attempts'], 9)

    async def test_lost_reply_stays_unknown_and_exception_text_is_not_saved(self):
        record = {}

        class Parent:
            async def service(self, *args):
                raise TimeoutError('private diagnostic text')

        session = session_with_progress(Parent, record, lambda: None)()
        with self.assertRaises(TimeoutError):
            await session.service(4664, 11, bytes(256))
        row = record['service_auth_progress'][0]
        self.assertFalse(row['response_known'])
        self.assertEqual(row['error_type'], 'TimeoutError')
        self.assertNotIn('private diagnostic text', json.dumps(record))

    async def test_non_authentication_calls_do_not_add_progress(self):
        record = {}

        class Parent:
            async def service(self, *args):
                return b'ok'

        def forbidden():
            raise AssertionError('Unrelated operation produced an authentication journal')

        session = session_with_progress(Parent, record, forbidden)()
        self.assertEqual(await session.service(5296, 5), b'ok')
        self.assertEqual(record, {})

    async def test_progress_budget_prevents_a_call_without_evidence(self):
        record = {'service_auth_progress': [{} for _ in range(32)]}

        class Parent:
            async def service(self, *args):
                raise AssertionError('Budget-exhausted operation was sent')

        session = session_with_progress(Parent, record, lambda: None)()
        with self.assertRaisesRegex(RuntimeError, 'budget'):
            await session.service(4664, 0)


if __name__ == '__main__':
    unittest.main(verbosity=2)
