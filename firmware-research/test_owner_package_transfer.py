"""Pure bounded transfer and uncertain-reply tests; no radio or credentials."""
import asyncio
from collections import Counter
import struct
import unittest

from owner_package_transfer import FixedPackageFiles, transfer


def files():
    return {'cxu-' + stem*16 + suffix: bytes([index]) * (266240 if suffix == '.bin' else 256)
            for index, (stem, suffix) in enumerate((('a', '.bin'), ('a', '.sig'), ('b', '.bin'), ('b', '.sig')), 1)}


class MemoryFiles:
    def __init__(self, *, maximum=1000, capacity=True, fault=None):
        self.data, self.handles, self.listings = {}, {}, {}
        self.maximum, self.capacity, self.fault = maximum, capacity, fault
        self.next = 1
        self.calls = Counter()
        self.tripped = False

    def handle(self):
        result = struct.pack('<I', self.next)
        self.next += 1
        return result

    async def rpc(self, op, raw):
        self.calls[op] += 1
        if op == (4826, 0):
            return 0, b'\1'
        if op == (4826, 1):
            return 0, b'\1\0\0\0\0'
        if op == (4826, 26):
            return 0, struct.pack('<I', self.maximum)
        if op == (4956, 0):
            return 0, struct.pack('<6Ii', 8*1024*1024, 1024*1024, 100, 40 if self.capacity else 3, 0, 0, 0)
        if op == (4826, 11):
            handle = self.handle()
            self.listings[handle] = raw[1:-1].decode()
            return 0, handle
        if op == (4826, 13):
            return (0, b'exists') if self.listings[raw] in self.data else (1, b'')
        if op == (4826, 12):
            del self.listings[raw]
            return 0, b''
        if op == (4826, 2):
            name = raw[5:-1].decode()
            mode = 'read' if raw[:5] == b'\0\1\0\0\0' else 'write'
            if mode == 'write':
                assert raw[:5] == b'\0\0\1\1\1' and name not in self.data
                self.data[name] = bytearray()
            else:
                assert name in self.data
            handle = self.handle()
            self.handles[handle] = [name, mode, 0]
            if mode == 'write' and self.fault == 'open_reply_lost' and not self.tripped:
                self.tripped = True
                raise TimeoutError('modeled open acknowledgement loss')
            return 0, handle
        if op == (4826, 3):
            del self.handles[raw]
            if self.fault == 'close_reply_lost' and not self.tripped:
                self.tripped = True
                raise TimeoutError('modeled close acknowledgement loss')
            return 0, b''
        name, mode, offset = self.handles[raw[:4]]
        count = int.from_bytes(raw[4:8], 'little')
        if op == (4826, 5):
            assert mode == 'write' and len(raw[8:]) == count
            self.data[name].extend(raw[8:])
            if self.fault == 'write_reply_lost' and not self.tripped:
                self.tripped = True
                raise TimeoutError('modeled write acknowledgement loss')
            return 0, struct.pack('<I', count)
        assert op == (4826, 4) and mode == 'read'
        part = bytes(self.data[name][offset:offset+count])
        self.handles[raw[:4]][2] += len(part)
        if self.fault == 'bad_read' and part and not self.tripped:
            self.tripped = True
            part = bytes([part[0] ^ 1]) + part[1:]
        return 0, struct.pack('<I', len(part)) + part


class FileTransferTests(unittest.IsolatedAsyncioTestCase):
    async def test_complete_pairs_read_every_byte_and_eof_then_close(self):
        for maximum in (64, 1000, 4096):
            with self.subTest(maximum=maximum):
                expected = files()
                gate, native = FixedPackageFiles(expected), MemoryFiles(maximum=maximum)
                report = await transfer(gate, native.rpc)
                self.assertTrue(all(item['verified'] and item['closed'] for item in report['files']))
                self.assertEqual({name: bytes(raw) for name, raw in native.data.items()}, expected)
                self.assertFalse(native.handles or native.listings)
                self.assertEqual(native.calls[(4826, 2)], 8)
                self.assertEqual(native.calls[(4826, 3)], 8)
                self.assertLessEqual(report['requests'], 20000)

    async def test_full_disk_and_existing_file_refuse_before_any_create(self):
        for condition in ('disk', 'existing'):
            gate, native = FixedPackageFiles(files()), MemoryFiles(capacity=condition != 'disk')
            if condition == 'existing':
                native.data[next(iter(gate.files))] = b'preserve existing file'
            before = dict(native.data)
            with self.assertRaises(ValueError):
                await transfer(gate, native.rpc)
            self.assertEqual(native.data, before)
            self.assertEqual(native.calls[(4826, 2)], 0)
            self.assertEqual(native.calls[(4826, 5)], 0)

    async def test_retained_restore_packages_are_read_only_and_need_no_new_file_space(self):
        expected = files()
        gate, native = FixedPackageFiles(expected, verify_only=True), MemoryFiles(capacity=False)
        native.data = {name: bytearray(raw) for name, raw in expected.items()}
        report = await transfer(gate, native.rpc)
        self.assertTrue(all(item['verified'] and item['closed'] for item in report['files']))
        self.assertEqual(native.calls[(4826, 5)], 0)
        self.assertEqual(native.calls[(4956, 0)], 0)
        self.assertEqual(report['created'], [])

    async def test_lost_write_ack_is_not_replayed_or_mistaken_for_verified_data(self):
        gate, native = FixedPackageFiles(files()), MemoryFiles(fault='write_reply_lost')
        with self.assertRaises(TimeoutError):
            await transfer(gate, native.rpc)
        self.assertEqual(native.calls[(4826, 5)], 1)
        self.assertFalse(gate.verified)
        self.assertTrue(gate.report()['files'][0]['closed'])
        self.assertEqual(gate.report()['uncertain_opens'], [])
        self.assertEqual(len(native.data[next(iter(gate.files))]), 1000)
        self.assertFalse(native.handles)

    async def test_lost_open_ack_does_not_guess_a_handle_or_remove_any_file(self):
        gate, native = FixedPackageFiles(files()), MemoryFiles(fault='open_reply_lost')
        with self.assertRaises(TimeoutError):
            await transfer(gate, native.rpc)
        self.assertEqual(native.calls[(4826, 2)], 1)
        self.assertEqual(native.calls[(4826, 3)], 0)
        self.assertEqual(native.calls[(4826, 5)], 0)
        self.assertFalse(gate.verified)
        self.assertFalse(gate.report()['files'][0]['closed'])
        self.assertEqual(len(gate.report()['uncertain_opens']), 1)

    async def test_lost_close_ack_is_not_replayed_and_remains_uncertain(self):
        gate, native = FixedPackageFiles(files()), MemoryFiles(fault='close_reply_lost')
        with self.assertRaises(TimeoutError):
            await transfer(gate, native.rpc)
        self.assertEqual(native.calls[(4826, 3)], 1)
        self.assertFalse(gate.report()['files'][0]['closed'])
        self.assertEqual(len(gate.report()['uncertain_closes']), 1)
        self.assertFalse(gate.verified)

    async def test_changed_readback_fails_without_stage_delete_or_retry(self):
        gate, native = FixedPackageFiles(files()), MemoryFiles(fault='bad_read')
        with self.assertRaises(ValueError):
            await transfer(gate, native.rpc)
        self.assertFalse(gate.verified)
        self.assertFalse(native.handles)
        self.assertEqual(native.calls[(4826, 2)], 2)
        self.assertEqual(native.calls[(4826, 7)], 0)

    async def test_unrelated_paths_commands_and_handles_are_refused_locally(self):
        gate = FixedPackageFiles(files())
        for op, raw in (((4826, 7), b'\0anything\0'), ((4842, 1), bytes(196)),
                        ((5130, 8), b'\3'), ((4826, 11), b'\0Settings/\0'),
                        ((4826, 4), bytes(8)), ((4826, 3), b'abcd'),
                        ((4826, 2), b'\0\0\1\1\1cxu-' + b'a'*16 + b'.bin\0')):
            with self.assertRaises(ValueError):
                gate.begin(op, raw)
        self.assertFalse(gate.created)


if __name__ == '__main__':
    unittest.main()
