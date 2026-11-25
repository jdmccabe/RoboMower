"""Fixed snapshot host protocol checks with a fake transport."""
import struct
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

import collector_settings_snapshot_trial as host


def sample_records():
    return [bytes([0]) + bytes([index + 1]) * 83 for index in range(12)]


class Admission(unittest.TestCase):
    def test_only_fixed_read_shapes_are_added(self):
        for payload in host.snapshot.READ_ARGUMENTS:
            host.audit(host.snapshot.SETTINGS_READ, payload)
        host.audit(host.snapshot.HEAP_READ, b'')
        for operation, payload in (
            (host.snapshot.SETTINGS_READ, struct.pack('<III', 0x292, 680, 84)),
            (host.snapshot.SETTINGS_READ, struct.pack('<III', 0x293, 680, 40)),
            (host.snapshot.HEAP_READ, b'\0'), ((4804, 3), bytes(96)),
            ((4804, 4), b''), ((5412, 8), bytes(87)), ((5612, 1), struct.pack('<I', 8)),
            ((4842, 1), bytes(196)), ((4562, 0), b''), ((4664, 4), bytes(16)),
        ):
            with self.subTest(operation=operation), self.assertRaises(RuntimeError):
                host.audit(operation, payload)

    def test_native_fixed_length_reply_uses_only_requested_bytes(self):
        self.assertEqual(host.slice_bytes(0, b'test' + bytes(36), 4), b'test')
        self.assertEqual(host.slice_bytes(0, b'x' * 40, 40), b'x' * 40)
        for code, raw, width in ((1, b'', 4), (0, b'test', 4), (0, b'test' + b'x' * 36, 4),
                                 (0, bytes(40), 84)):
            with self.subTest(code=code, width=width), self.assertRaises(RuntimeError):
                host.slice_bytes(code, raw, width)

    def test_default_and_incomplete_owner_setup_never_reach_the_radio(self):
        with patch.object(host, 'adapter', side_effect=AssertionError('Unexpected live action')):
            self.assertEqual(host.main([]), 0)
            for action in ('--upload', '--execute', '--capture'):
                with self.assertRaisesRegex(RuntimeError, 'Fresh owner ready'):
                    host.main([action, '--owner-ready', '--pico-detached'])


class Snapshot(unittest.IsolatedAsyncioTestCase):
    def replies(self):
        records = sample_records()
        replies = []
        for data in records:
            replies.extend((0, data[offset:offset + width].ljust(40, b'\0'))
                           for offset, width in ((0, 40), (40, 40), (80, 4)))
        return records, replies

    async def test_exact_record_bytes_require_two_identical_sweeps(self):
        records, replies = self.replies()
        get = AsyncMock(side_effect=replies * 2)
        record = {'settings_reads': []}
        result = await host.read_records(get, record, lambda: None)
        self.assertEqual(result, records)
        calls = [args.args[1] for args in get.await_args_list]
        self.assertEqual(len(calls), 72)
        self.assertEqual(calls[:36], calls[36:])
        self.assertEqual(set(calls), host.snapshot.READ_ARGUMENTS)

    async def test_invalid_drift_or_used_record_never_yields_a_preimage(self):
        _, replies = self.replies()
        drift = replies[:]
        drift[-1] = (0, b'x' * 4 + bytes(36))
        used = replies[:]
        used[24] = (0, b'\1' + used[24][1][1:])
        for sample, expected, calls in (([(1, b'')], 'invalid bytes', 1),
                                        (replies + drift, 'differed', 72),
                                        (used * 2, 'marked used', 72)):
            get = AsyncMock(side_effect=sample)
            with self.subTest(expected=expected), self.assertRaisesRegex(RuntimeError, expected):
                await host.read_records(get, {'settings_reads': []}, lambda: None)
            self.assertEqual(get.await_count, calls)

    async def test_post_boot_policy_is_separate_from_activation_preflight(self):
        preflight = AsyncMock()
        post_boot = AsyncMock()
        kernel = SimpleNamespace(fresh_status=preflight)
        isolated = SimpleNamespace(make_kernel=lambda _: kernel)
        with patch.object(host.prior.old, 'isolated', return_value=isolated), \
             patch.object(host, 'post_boot_status', post_boot):
            patched = host.adapter().make_kernel({})
            await patched.fresh_status(None, {'restart_frame_transmitted': True})
            await patched.fresh_status(None, {'restart_frame_transmitted': True, 'stage_acknowledged': True})
        preflight.assert_awaited_once()
        post_boot.assert_awaited_once()
        session = SimpleNamespace(service=AsyncMock(return_value=b'\0'))
        safe = dict(stopped_state=5, active_error=0, driver_owner=0, pin_required=0, power_mode=1)
        with patch.object(host.prior.old.accepted, 'fresh_status', new=AsyncMock()), \
             patch.object(host.prior.access, 'current', new=AsyncMock()), \
             patch.object(host.prior.access, 'getter', new=AsyncMock(side_effect=[b'\1', b'\0'])):
            await host.post_boot_status(session, safe)
            self.assertEqual(safe['post_boot_auth']['local_operator'], 1)
            with self.assertRaisesRegex(RuntimeError, 'post-boot mower state'):
                await host.post_boot_status(session, dict(safe, stopped_state=3))


if __name__ == '__main__':
    unittest.main(verbosity=2)
