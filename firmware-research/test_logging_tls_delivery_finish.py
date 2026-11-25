import struct
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import logging_tls_delivery_finish as h


class Completion(unittest.IsolatedAsyncioTestCase):
    async def test_native_hash_requires_success_exact_shape_and_local_signed_digest(self):
        name = h.RETAINED[0]
        digest = h.sha256(h.FILES[name]).digest()
        session = SimpleNamespace(rpc=AsyncMock(return_value=(0, struct.pack('<I', 32) + digest)))
        self.assertEqual((await h.native_hash(session, name))['sha256'], digest.hex())
        for code, raw in ((1, struct.pack('<I', 32) + digest), (0, b'bad'),
                          (0, struct.pack('<I', 31) + digest), (0, struct.pack('<I', 32) + bytes(32))):
            session.rpc.return_value = code, raw
            with self.assertRaises(RuntimeError): await h.native_hash(session, name)

    async def test_absence_or_exact_file_only_and_every_listing_closes(self):
        session = SimpleNamespace(file=AsyncMock(side_effect=[(0, b'abcd'), (1, b''), (0, b'')]))
        self.assertFalse(await h.signature_present(session))
        self.assertEqual(session.file.await_args_list[-1].args, (12, b'abcd'))
        row = struct.pack('<IIBII', 256, 0, 0, 0, 0) + h.SIGNATURE.encode() + b'\0'
        session.file = AsyncMock(side_effect=[(0, b'abcd'), (0, row), (1, b''), (0, b'')])
        self.assertTrue(await h.signature_present(session))
        session.file = AsyncMock(side_effect=[(0, b'abcd'), (2, b''), (0, b'')])
        with self.assertRaises(RuntimeError): await h.signature_present(session)
        self.assertEqual(session.file.await_args_list[-1].args, (12, b'abcd'))

    async def test_unacknowledged_signature_write_closes_and_never_claims_verification(self):
        session = SimpleNamespace(file=AsyncMock(side_effect=[(0, b'abcd'), (1, b''), (0, b'')]))
        record = {}
        with patch.object(h.login.trace, 'durable_claim'), patch.object(h, 'PLAN', SimpleNamespace(read_bytes=lambda: b'plan')):
            with self.assertRaises(RuntimeError): await h.write_signature(session, record, lambda: None)
        self.assertEqual(session.file.await_args_list[-1].args, (3, b'abcd'))
        self.assertNotIn('signature_write_readback_verified', record)
        raw = h.FILES[h.SIGNATURE]
        session.file = AsyncMock(side_effect=[(0, b'abcd'), (0, struct.pack('<I', 128)),
            (0, struct.pack('<I', 128)), (0, b''), (0, b'efgh'),
            (0, struct.pack('<I', 128) + raw[:128]), (0, struct.pack('<I', 128) + raw[128:]),
            (0, bytes(4)), (0, b'')])
        record = {}
        with patch.object(h.login.trace, 'durable_claim'), patch.object(h, 'PLAN', SimpleNamespace(read_bytes=lambda: b'plan')):
            await h.write_signature(session, record, lambda: None)
        self.assertTrue(record['signature_write_readback_verified'])
        self.assertEqual(session.file.await_args_list[-1].args, (3, b'efgh'))

    async def test_default_offline_and_arbitrary_file_open_refused(self):
        with patch.object(h, 'execute', side_effect=AssertionError('Hardware')):
            self.assertEqual(h.main([]), 0)
        session = h.Session(None, h.common.provision.initial_record(), lambda: None)
        with self.assertRaisesRegex(RuntimeError, 'Only fixed rollback'):
            await session.file(2, b'\0\0\1\1\1Other.sig\0')


if __name__ == '__main__':
    unittest.main()
