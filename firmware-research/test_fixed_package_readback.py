"""Fixed file-read failure and closure behavior, using a synthetic RPC peer."""
import hashlib
from pathlib import Path
import struct
import unittest
from unittest.mock import AsyncMock, patch

import fixed_package_readback as reader

NAME = 'cxu-d2a17942e9e0c532.bin'
FILES = {NAME: bytes(range(256))*1040, NAME.replace('.bin', '.sig'): b's'*256}


class Peer:
    def __init__(self):
        self.calls = []
        self.current = b''
        self.offset = 0
        self.fail = None
        self.reads = 0

    async def rpc(self, major, minor, data):
        self.calls.append((major, minor, data))
        assert major == 4826 and minor in (2, 3, 4), 'Reader attempted a non-read operation'
        if minor == 2:
            assert data.startswith(b'\0\1\0\0\0') and data.endswith(b'\0')
            self.current, self.offset = FILES[data[5:-1].decode()], 0
            return 0, b'HAND'
        assert data[:4] == b'HAND'
        if minor == 3:
            return (1, b'') if self.fail == 'close' else (0, b'')
        self.reads += 1
        count, = struct.unpack('<I', data[4:])
        assert 1 <= count <= 512
        if self.fail == 'timeout':
            raise TimeoutError('synthetic lost reply')
        body = self.current[self.offset:self.offset+count]
        self.offset += len(body)
        if self.fail == 'eof' and not body:
            body = b'x'
        raw = struct.pack('<I', len(body))+body
        if self.fail == 'result':
            return 1, raw
        if self.fail == 'count':
            return 0, struct.pack('<I', len(body)-1)+body
        if self.fail == 'bytes':
            return 0, raw[:-1]+bytes([raw[-1]^1])
        return 0, raw


class Readback(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.peer, self.record = Peer(), {}
        self.sleeper = patch.object(reader.asyncio, 'sleep', new_callable=AsyncMock)
        self.sleep = self.sleeper.start()
        self.addCleanup(self.sleeper.stop)
        self.awaker = patch.object(reader, 'keep_awake', new_callable=AsyncMock)
        self.awake = self.awaker.start()
        self.addCleanup(self.awaker.stop)

    async def run_reader(self):
        await reader.verify_files(self.peer, FILES, self.record, lambda: None)

    async def test_success_requires_every_byte_eof_close_and_small_paced_reads(self):
        await self.run_reader()
        self.assertEqual(self.record['file_readbacks'], [dict(name=name, bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())
                                                       for name, raw in FILES.items()])
        self.assertTrue(all(row['closed'] and row['eof_checked'] for row in self.record['readback_progress']))
        self.assertEqual(self.sleep.await_count, 521)
        self.assertTrue(all(call.args == (0.02,) for call in self.sleep.await_args_list))
        self.assertEqual(self.awake.await_count, 6)

    async def test_lost_read_reply_closes_once_records_unknown_and_does_not_retry(self):
        self.peer.fail = 'timeout'
        with self.assertRaises(TimeoutError):
            await self.run_reader()
        self.assertEqual(self.peer.reads, 1)
        self.assertEqual([minor for _, minor, _ in self.peer.calls], [2, 4, 3])
        self.assertEqual(self.record['file_readbacks'], [])
        progress = self.record['readback_progress'][0]
        self.assertTrue(progress['closed'])
        self.assertEqual(progress['last_read'], dict(offset=0, requested=512, response_received=False))

    async def test_wrong_native_result_count_or_bytes_cannot_verify(self):
        for failure in ('result', 'count', 'bytes'):
            self.peer, self.record = Peer(), {}
            self.peer.fail = failure
            with self.subTest(failure=failure), self.assertRaisesRegex(RuntimeError, 'readback differs'):
                await self.run_reader()
            self.assertEqual(self.record['file_readbacks'], [])
            self.assertTrue(self.record['readback_progress'][0]['closed'])
            self.assertEqual(self.peer.reads, 1)

    async def test_trailing_data_cannot_verify_even_when_expected_prefix_matches(self):
        self.peer.fail = 'eof'
        with self.assertRaisesRegex(RuntimeError, 'trailing'):
            await self.run_reader()
        self.assertEqual(self.record['file_readbacks'], [])
        self.assertTrue(self.record['readback_progress'][0]['closed'])

    async def test_lost_close_blocks_verification_and_next_file(self):
        self.peer.fail = 'close'
        with self.assertRaises(RuntimeError):
            await self.run_reader()
        self.assertEqual(self.record['file_readbacks'], [])
        self.assertEqual(sum(minor == 2 for _, minor, _ in self.peer.calls), 1)
        self.assertFalse(self.record['readback_progress'][0]['closed'])

    async def test_other_files_or_bad_fixed_sizes_are_refused_before_rpc(self):
        for files in ({'other.bin': b'', 'other.sig': b''}, FILES | {'extra': b''},
                      FILES | {NAME: b'short'}, {NAME: FILES[NAME], NAME.replace('.bin', '.sig'): b'short'}):
            with self.subTest(names=list(files)), self.assertRaises(RuntimeError):
                await reader.verify_files(self.peer, files, self.record, lambda: None)
        self.assertEqual(self.peer.calls, [])

    async def test_changed_admission_preserves_failed_stage_claims_and_default_is_offline(self):
        import fota_flag_restore_readback as host
        before = (host.FAILED/'result.json').read_bytes()
        self.assertEqual(host.reviewed()['after_sha'], host.install.BASE_SHA)
        with patch.object(host.install, 'NativeOperationGate', side_effect=AssertionError('No hardware')):
            self.assertEqual(host.main([]), 0)
        self.assertEqual((host.FAILED/'result.json').read_bytes(), before)
        self.assertNotEqual(host.claim('restore'), host.recovery.restore_claim('restore'))
        self.assertEqual(host.claim('restore').parent, host.PRIVATE)


if __name__ == '__main__':
    unittest.main(verbosity=2)
