"""Host-only retained restore tests with fake files; no hardware or real PIN."""
import asyncio
import unittest

from owner_retained_pair_transfer import RetainedPairFiles, transfer
from test_owner_package_transfer import MemoryFiles, files


class RetainedPairTests(unittest.IsolatedAsyncioTestCase):
    loop_factory = asyncio.SelectorEventLoop
    def setup_transfer(self, **options):
        expected = files()
        retained = set(list(expected)[2:])
        gate = RetainedPairFiles(expected, retained)
        native = MemoryFiles(**options)
        native.data = {n: bytearray(expected[n]) for n in retained}
        return gate, native

    async def test_reuse_verified_before_creating_only_new_pair(self):
        gate, native = self.setup_transfer()
        async def rpc(op, data):
            if op == (4826, 2) and data.startswith(b'\0\0\1\1\1'):
                self.assertLessEqual(gate.retained, gate.verified)
            return await native.rpc(op, data)
        report = await transfer(gate, rpc)
        self.assertEqual(set(report['created']), set(gate.files)-gate.retained)
        self.assertEqual(native.calls[(4826, 2)], 6)
        self.assertEqual(native.calls[(4826, 7)], 0)
        self.assertEqual({n: bytes(v) for n, v in native.data.items()}, dict(gate.files))
        self.assertTrue(all(r['verified'] and r['closed'] for r in report['files']))

    async def test_wrong_short_or_extended_retained_file_prevents_all_writes(self):
        for fault in ('wrong', 'short', 'extended'):
            with self.subTest(fault=fault):
                gate, native = self.setup_transfer()
                name = next(n for n in gate.retained if n.endswith('.bin'))
                if fault == 'wrong': native.data[name][0] ^= 1
                elif fault == 'short': native.data[name] = native.data[name][:-1]
                else: native.data[name] += b'x'
                before = dict(native.data)
                with self.assertRaises(ValueError): await transfer(gate, native.rpc)
                self.assertEqual(native.data, before)
                self.assertFalse(gate.created)
                self.assertEqual(native.calls[(4826, 5)], 0)
                self.assertFalse(native.handles)

    async def test_unexpected_new_path_and_low_capacity_preserve_everything(self):
        for fault in ('exists', 'capacity'):
            gate, native = self.setup_transfer(capacity=fault != 'capacity')
            if fault == 'exists': native.data[next(n for n in gate.files if n not in gate.retained)] = b'preserve'
            before = dict(native.data)
            with self.assertRaises(ValueError): await transfer(gate, native.rpc)
            self.assertEqual(native.data, before)
            self.assertFalse(gate.created)
            self.assertEqual(native.calls[(4826, 2)], 0)

    async def test_lost_read_or_close_reply_does_not_create_or_retry(self):
        for fault in ('read', 'close'):
            gate, native = self.setup_transfer()
            tripped = False
            async def rpc(op, data):
                nonlocal tripped
                result = await native.rpc(op, data)
                if not tripped and op == ((4826, 4) if fault == 'read' else (4826, 3)):
                    tripped = True
                    raise TimeoutError('lost reply')
                return result
            with self.assertRaises(TimeoutError): await transfer(gate, rpc)
            self.assertFalse(gate.created)
            self.assertEqual(native.calls[(4826, 5)], 0)
            self.assertEqual(native.calls[(4826, 3)], 1)
            self.assertFalse(gate.verified)

    async def test_lost_new_write_is_not_replayed(self):
        gate, native = self.setup_transfer(fault='write_reply_lost')
        with self.assertRaises(TimeoutError): await transfer(gate, native.rpc)
        self.assertEqual(native.calls[(4826, 5)], 1)
        self.assertEqual(gate.verified, set(gate.retained))
        self.assertFalse(native.handles)

    async def test_restore_mode_reads_all_files_without_creating(self):
        gate, native = self.setup_transfer(capacity=False)
        gate.verify_only = True
        native.data = {n: bytearray(v) for n, v in gate.files.items()}
        report = await transfer(gate, native.rpc)
        self.assertFalse(report['created'])
        self.assertTrue(all(r['verified'] for r in report['files']))
        self.assertEqual(native.calls[(4956, 0)], 0)
        self.assertEqual(native.calls[(4826, 5)], 0)

    async def test_retained_creation_and_unverified_stage_material_are_forbidden(self):
        gate, native = self.setup_transfer()
        name = next(iter(gate.retained))
        with self.assertRaises(ValueError): gate.begin((4826, 2), b'\0\0\1\1\1'+name.encode()+b'\0')
        self.assertFalse(gate.created)
        self.assertFalse(gate.verified)


if __name__ == '__main__': unittest.main(verbosity=2)
