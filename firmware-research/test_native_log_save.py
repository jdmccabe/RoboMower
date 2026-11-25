"""Normal log-save API scope and fresh-file selection, no hardware."""
import asyncio
import gzip
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch
from unittest.mock import AsyncMock

import native_log_save as h


def packet(op, data=b''):
    return h.frame(1, b'\0\xaf'+struct.pack('<HHH', *op, len(data))+data)


class Scope(unittest.TestCase):
    def test_save_requires_arm_and_is_never_replayed(self):
        s = h.SaveSession(object(), {})
        with self.assertRaises(RuntimeError): s.prepare_request(packet((5014, 6), b'\0'))
        s.save_armed = True
        s.prepare_request(packet((5014, 6), b'\0'))
        self.assertTrue(s.record['save_transmission_prepared'])
        with self.assertRaises(RuntimeError): s.prepare_request(packet((5014, 6), b'\0'))

    def test_no_authentication_settings_motion_reset_or_other_log_index(self):
        for op, args in (((4664, 10), b'\2'), ((4664, 11), b's'*256), ((4664, 15), b''),
                         ((4562, 0), b''), ((4736, 0), b'\0'), ((4586, 5), b''),
                         ((5014, 6), b'\1'), ((5014, 31), b''), ((4826, 2), b'x')):
            with self.subTest(op=op):
                with self.assertRaises(RuntimeError): h.SaveSession(object(), {}).prepare_request(packet(op, args))

    def test_zero_byte_placeholder_becoming_nonempty_is_new_data(self):
        p = 'LogMultiFile/debug_123.log.gzip'
        before = [dict(path=p, type=0, size=0)]
        after = [dict(path=p, type=0, size=4200), dict(path='LogMultiFile/debug_124.log.gzip',type=0,size=0)]
        self.assertEqual(h.changed_closed(before, after), after[:1])
        self.assertEqual(h.changed_closed(after, after), [])

    def test_unrelated_and_empty_files_never_selected(self):
        self.assertEqual(h.changed_closed([], [dict(path='Settings/private',type=0,size=99),
            dict(path='LogMultiFile/debug_20.log.gzip',type=0,size=0)]), [])

    def test_default_is_offline(self):
        with patch.object(h.read, 'BleakClient', side_effect=AssertionError('Native contact')):
            self.assertEqual(h.main([]), 0)

    def test_current_counter_budget_is_observed_without_historical_equality(self):
        current = h.observe_attempts(struct.pack('<4I', 5, 5, 5, 5))
        self.assertEqual(current, [5, 5, 5, 5])
        self.assertEqual(h.observe_attempts(struct.pack('<4I', *current), current=current), current)
        with self.assertRaises(RuntimeError):
            h.observe_attempts(struct.pack('<4I', 5, 5, 5, 4), current=current)

    def test_malformed_counter_budget_is_never_assumed_valid(self):
        for raw in (bytes(15), bytes(17), struct.pack('<4I', 5, 6, 5, 5)):
            with self.assertRaises(RuntimeError): h.observe_attempts(raw)


class Replies(unittest.IsolatedAsyncioTestCase):
    async def test_fresh_directory_and_live_counters_only_no_historical_startup_credit(self):
        from test_service_login_diagnostic import Lifecycle
        raw = gzip.compress(b'fresh saved bytes')
        name = 'LogMultiFile/debug_123.log.gzip'
        before = [dict(path=name, type=0, size=0)]
        after = [dict(path=name, type=0, size=len(raw))]
        class Client:
            async def __aenter__(self): return self
            async def __aexit__(self, *_args): pass
            start_notify, stop_notify = AsyncMock(), AsyncMock()
        class Linked:
            def __init__(self, client, *_args):
                self.client, self.buffer, self.report = client, bytearray(), {}
            def receive(self, *_args): pass
            async def read_status(self, *_args, **_kwargs):
                self.report['queries'] = [dict(result=0,text=h.read.VERSION),dict(result=0,value=h.read.SERIAL,
                    payload_hex=h.read.SERIAL.to_bytes(4,'little').hex())]
            async def close_link(self): self.report['close_link_response'] = 'fixture'
        class Native(Linked):
            async def service(self, major, minor):
                assert (major,minor)==(4664,22)
                return struct.pack('<4I',5,5,5,5)
            async def log_operation(self, minor):
                return {0:1,1:'LogMultiFile/debug_',2:'.log.gzip',3:100,4:0,5:name,6:1}[minor]
        class Files(Linked):
            instances = 0
            def __init__(self, client):
                super().__init__(client); self.index = Files.instances; Files.instances += 1
            async def list_files(self): self.report['files'] = before if self.index==0 else after
            async def read_file(self, path, size, output):
                assert path==name and size==len(raw); output.write_bytes(raw)
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);run=root/'run';run.mkdir();parent=root/'parent';parent.mkdir()
            (parent/'result.json').write_text(json.dumps(dict(attempts_before=[5,5,5,4],stable_version_checks=12)))
            # No historical files-before exists: only a fresh live listing is valid.
            plan=root/'plan.json';plan.write_text('{}')
            with patch.object(h,'PARENT',parent),patch.object(h,'PLAN',plan),patch.object(h,'CLAIM',root/'claim.json'), \
                 patch.object(h.read,'BleakClient',return_value=Client()),patch.object(h,'SaveSession',Native), \
                 patch.object(h.observer,'LogFiles',Files),patch.object(h.read,'keep_awake',return_value=None), \
                 patch.object(h.observer,'fingerprints',return_value=None), \
                 patch.object(h.read,'status_snapshot',side_effect=lambda _:Lifecycle().snapshot()), \
                 patch.object(h.observer.classifier,'classify',side_effect=AssertionError('Stale startup credit')), \
                 patch.object(h.asyncio,'sleep',return_value=None):
                record=dict(blocks=[]);await h.execute(run,record,b'')
            self.assertEqual(json.loads((run/'files-before.json').read_text()),before)
            self.assertEqual(record['attempts_before'],[5,5,5,5])
            self.assertEqual(record['historical_attempts_reference'],[5,5,5,4])
            self.assertNotIn('stable_version_checks',record)
            self.assertEqual(record['startup_classification']['kind'],'UNRUN_SAVE_ONLY_CAPTURE')
            self.assertEqual(record['status'],'NATIVE_DEBUG_LOG_SAVE_AND_CLOSED_BYTES_VERIFIED')

    async def test_malformed_boolean_and_native_rejection_fail(self):
        s = h.SaveSession(object(), {})
        for code, body in ((0, b'\2'), (1, b'\1'), (0, b'')):
            reply = h.frame(1,b'\1\xaf'+struct.pack('<HH',5014,6)+bytes([code])+struct.pack('<H',len(body))+body)
            with patch.object(s, 'exchange', return_value=reply):
                with self.assertRaises(RuntimeError): await s.log_operation(6)

    async def test_lost_save_reply_cannot_be_sent_again(self):
        class Lost(h.SaveSession):
            async def exchange(self, request, _predicate):
                self.prepare_request(request)
                raise TimeoutError('Lost ACK')
        s = Lost(object(), {}); s.save_armed = True
        with self.assertRaises(TimeoutError): await s.log_operation(6)
        with self.assertRaises(RuntimeError): await s.log_operation(6)


if __name__ == '__main__': unittest.main(verbosity=2)
