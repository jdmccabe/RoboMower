"""Focused restart, authentication and filesystem fences; no native client."""
import asyncio
from hashlib import sha256
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

import early_restart_logging as host
from ble_status import frame


def request(op, data=b''):
    return frame(1, b'\0\xaf'+struct.pack('<HHH', *op, len(data))+data)


class WireScope(unittest.TestCase):
    def test_closed_public_parser_handoff_preserves_a_partial_frame(self):
        client = object()
        hub = host.early.MainLinks(client)
        initial = host.LogFiles(client)
        initial.report['close_link_response'] = 'verified fixture'
        initial.buffer.extend(b'\x02\xfd')
        receiver = [initial]
        host.handoff_public_parser(hub, initial, receiver)
        self.assertIs(receiver[0], hub)
        self.assertEqual(hub.decoder.buffer, b'\x02\xfd')
        self.assertEqual(initial.buffer, b'')
        with self.assertRaises(RuntimeError):
            host.handoff_public_parser(hub, host.LogFiles(client), receiver)

    def test_restart_requires_claim_arm_and_can_only_be_prepared_once(self):
        session = host.RestartSession(object())
        with self.assertRaises(RuntimeError):
            session.prepare_request(request((4562, 0)))
        session.restart_armed = True
        session.prepare_request(request((4562, 0)))
        with self.assertRaises(RuntimeError):
            session.prepare_request(request((4562, 0)))

    def test_service_key2_challenge_and_signature_are_each_one_shot(self):
        session = host.RestartSession(object())
        for op, data in (((4664, 10), b'\2'), ((4664, 11), b'x'*256)):
            session.prepare_request(request(op, data))
            with self.assertRaises(RuntimeError):
                session.prepare_request(request(op, data))
        for data in (b'\1', b'\3', b''):
            with self.assertRaises(RuntimeError):
                host.RestartSession(object()).prepare_request(request((4664, 10), data))

    def test_restart_session_cannot_stage_clear_logs_edit_settings_or_move(self):
        for op, data in (((4842, 1), b'x'), ((4842, 2), b''), ((4550, 0), b'\1'),
                         ((4550, 1), b'\0'), ((4550, 4), b''), ((4562, 5), b''),
                         ((5296, 4), b'x'), ((4826, 5), b'x'), ((4586, 0), b'\1')):
            with self.assertRaises(RuntimeError):
                host.RestartSession(object()).prepare_request(request(op, data))

    def test_filesystem_only_allows_exact_prefix_closed_logs_and_bounded_reads(self):
        session = host.LogFiles(object())
        for op, data in (((4826, 11), b'\0LogMultiFile/\0'),
                         ((4826, 2), b'\0\1\0\0\0LogMultiFile/debug_123.log.gzip\0'),
                         ((4826, 4), b'abcd'+struct.pack('<I', 1800))):
            session.prepare_request(request(op, data))
        for op, data in (((4826, 11), b'\0\0'), ((4826, 2), b'\0\1\0\0\0Other/file\0'),
                         ((4826, 2), b'\0\3\0\0\0LogMultiFile/debug_123.log.gzip\0'),
                         ((4826, 4), b'abcd'+struct.pack('<I', 1801)),
                         ((4826, 5), b'x'), ((4664, 10), b'\2'), ((4562, 0), b'')):
            with self.assertRaises(RuntimeError):
                session.prepare_request(request(op, data))

    def test_finite_file_budget_and_parent_stream_budget_remain(self):
        files = host.LogFiles(object())
        files.rpc_count = 1000
        with self.assertRaises(RuntimeError):
            files.prepare_request(request((4826, 0)))
        restart = host.RestartSession(object())
        restart.rpc_count = 180
        with self.assertRaises(RuntimeError):
            restart.prepare_request(request((96, 0)))

    def test_default_is_offline(self):
        with patch.object(host.read, 'BleakClient', side_effect=AssertionError('Native I/O')):
            self.assertEqual(host.main([]), 0)


class Evidence(unittest.IsolatedAsyncioTestCase):
    def test_fresh_empty_placeholder_becomes_new_closed_startup_log(self):
        name = 'LogMultiFile/debug_123.log.gzip'
        before = [dict(path=name, type=0, size=0)]
        after = [dict(path=name, type=0, size=100)]
        record = dict(baseline_files=before, baseline_log_sequence=123)
        self.assertEqual(host.select_startup_files(after, record), after)

    def test_fresh_snapshot_excludes_old_nonempty_and_still_empty_logs(self):
        old = dict(path='LogMultiFile/debug_122.log.gzip', type=0, size=100)
        empty = dict(path='LogMultiFile/debug_123.log.gzip', type=0, size=0)
        self.assertEqual(host.select_startup_files([old,empty], dict(baseline_files=[old,empty])), [])
        with self.assertRaises(RuntimeError):
            host.select_startup_files([old], dict(baseline_files=[old,old]))

    async def test_lost_enable_reply_is_followed_by_one_disable_not_an_enable_retry(self):
        class Hub:
            client = object()
            close = AsyncMock()
        control = AsyncMock(side_effect=[TimeoutError('Lost enable'), None])
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(host, 'identified', return_value=None), \
             patch.object(host.early.TimedStream, 'logging_getter', return_value=0), \
             patch.object(host.early.TimedStream, 'control', control):
            record = {}
            with self.assertRaises(TimeoutError):
                await host.observe(Hub(), Path(directory), record, lambda: None, b'')
            self.assertEqual([call.args[0] for call in control.await_args_list], [True, False])
            self.assertTrue(record['disable_acknowledged'])
            self.assertNotIn('enable_acknowledged', record)

    async def test_saved_snapshot_claim_prevents_partial_file_replay(self):
        with patch.object(host, 'identified', side_effect=AssertionError('Snapshot replay')):
            with self.assertRaises(RuntimeError):
                await host.saved_logs(object(), Path('.'), {'saved_log_capture_started': True}, lambda: None)

    async def test_bad_fingerprint_stops_before_retaining_bad_block(self):
        with patch.object(host.read, 'keep_awake', return_value=None), \
             patch.object(host.read.verifier, 'read_fingerprint', return_value=b'x'*32):
            rows = []
            with self.assertRaises(RuntimeError):
                await host.fingerprints(object(), rows, bytes(0x200000), lambda: None)
            self.assertEqual(rows, [])

    async def test_read_only_attachment_failure_does_not_enable_logging_or_restart(self):
        class Hub:
            client = object()
        with patch.object(host, 'identified', side_effect=TimeoutError('Main unavailable')), \
             patch.object(host.early.TimedStream, 'control', side_effect=AssertionError('Logging mutation')), \
             patch.object(host, 'send_restart_once', side_effect=AssertionError('Restart replay')), \
             patch.object(host.asyncio, 'sleep', return_value=None):
            record = {}
            with self.assertRaises(RuntimeError):
                await host.observe(Hub(), Path('.'), record, lambda: None, b'')
            self.assertEqual(len(record['read_only_attach_errors']), 4)
            self.assertNotIn('enable_claimed', record)

    async def test_restart_helper_records_transmission_before_transport_and_refuses_replay(self):
        class Client:
            async def write_gatt_char(self, *_args, **_kwargs):
                raise OSError('transport lost')
        class Session(host.RestartSession):
            async def service(self, *args):
                return b'\2'
        session = Session(Client())
        session.restart_armed = True
        record, persisted = {}, []
        with self.assertRaises(OSError):
            await host.send_restart_once(session, record, lambda: persisted.append(dict(record)))
        self.assertTrue(persisted[0]['restart_transmission_begun'])
        with self.assertRaises(RuntimeError):
            await host.send_restart_once(session, record, lambda: None)


class Plan(unittest.TestCase):
    def test_seal_change_and_existing_claim_are_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)/'firmware-research'
            root.mkdir()
            name = 'early_restart_logging.py'
            (root/name).write_text('one')
            plan = root/'plan.json'
            plan.write_text(json.dumps(dict(sources={name: sha256((root/name).read_bytes()).hexdigest()}, proofs={})))
            receipt = root.parent/'docs/verification/native-autofota-baseline-cleanup-live-2026-11-15.json'
            receipt.parent.mkdir(parents=True)
            receipt.write_text(json.dumps(dict(status='BASELINE_PRESERVED_OWN_RESTORE_INVALIDATED_FOR_RECOVERY_STARTUP_UNACCEPTED')))
            claim = root/'claim.json'
            with patch.object(host.read, 'ROOT', root), patch.object(host, 'PLAN', plan), \
                 patch.object(host, 'CLAIM', claim), patch.object(host, 'AUTH_CLAIM', root/'auth-claim.json'), patch.object(host, 'SOURCES', (name,)), \
                 patch.object(host.logs, 'audit', return_value=b'baseline'):
                self.assertEqual(host.preparation()[0], b'baseline')
                claim.write_text('{}')
                with self.assertRaises(RuntimeError):
                    host.preparation()
                claim.unlink()
                (root/'auth-claim.json').write_text('{}')
                with self.assertRaises(RuntimeError):
                    host.preparation()
                (root/'auth-claim.json').unlink()
                (root/name).write_text('two')
                with self.assertRaises(RuntimeError):
                    host.preparation()


if __name__ == '__main__':
    unittest.main(verbosity=2)
