"""Exercise the finite capture acceptance and recovery gates without a radio."""
import gzip
import json
import struct
import unittest
from unittest.mock import AsyncMock, patch

import cbor2
import collector_acquisition as acquisition
import collector_recording_trial as trial
from test_native_staged_loader import NativeBoot, RAM_ENTRY, RAM_STACK


def log_document():
    responses = {(major << 16) | minor: bytes(size)
                 for _, (major, minor), _, size in acquisition.patch.profile.READS}
    return dict(swPkgVersion='test', cfgPkgVersion='test',
                nodes=[dict(ni=0, name='Main', type=40, swVersionString=acquisition.decoder.VERSION)],
                recordings=[dict(sc=i + 1, st=0, ms=(i + 1) * 5000,
                                 rsp=[dict(ni=0, a={'s': dict(responses)})]) for i in range(12)])


def compressed(document):
    return gzip.compress(cbor2.dumps(document), mtime=0)


class RecordingHostTests(unittest.IsolatedAsyncioTestCase):
    def test_native_bootloader_loads_both_exact_sparse_workers(self):
        for mode in trial.SPECS:
            bundle = trial.bundle(mode)
            vm = NativeBoot(bundle['header'] + bundle['payload'])
            vm.run()
            self.assertEqual(vm.entered, {'entry': RAM_ENTRY, 'msp': RAM_STACK})
            self.assertEqual(bytes(vm.cpu.mem_read(0x20000000, len(bundle['payload']))), bundle['payload'])
        self.assertEqual(trial.adapter().bundle('restore')['after_sha'], trial.BASE)

    def test_complete_log_requires_every_expected_response_and_no_extra_stream(self):
        document = log_document()
        raw = compressed(document)
        value = acquisition.verify_log(raw)
        self.assertEqual((value['samples'], value['responses_per_sample'], value['raw_ms_span']), (12, 8, 55000))
        with self.assertRaises(ValueError):
            acquisition.verify_log(raw + b'x')
        for failure in ('missing', 'wrong_width', 'skipped_cycle', 'time_reset'):
            document = log_document()
            first = document['recordings'][0]
            responses = first['rsp'][0]['a']['s']
            if failure == 'missing':
                responses.pop(next(iter(responses)))
            elif failure == 'wrong_width':
                key = next(iter(responses))
                responses[key] += b'\0'
            elif failure == 'skipped_cycle':
                document['recordings'][1]['sc'] += 2
            else:
                document['recordings'][1]['ms'] = first['ms']
            with self.subTest(failure=failure), self.assertRaises(RuntimeError):
                acquisition.verify_log(compressed(document))

    def test_debug_wire_shape_matches_owned_idle_capture(self):
        result = json.loads((trial.prior.second.PRIVATE / trial.prior.OBSERVATION).read_bytes())
        raw = bytes.fromhex(result['slot8_runtime']['5612/0']['decoded']['payload_hex'])
        value = acquisition.decode_status(raw)
        self.assertEqual((value['state'], value['error'], value['path']), (0, 0, acquisition.MARKER))
        with self.assertRaises(RuntimeError):
            acquisition.decode_status(raw + b'x')

    async def test_observation_waits_for_active_then_idle_without_a_stop(self):
        session = AsyncMock()
        record = {}
        values = [dict(state=state, error=0) for state in (0, 3, 6, 8, 0)]
        with patch.object(acquisition, 'status', new=AsyncMock(side_effect=values)), \
             patch.object(acquisition.asyncio, 'sleep', new=AsyncMock()):
            await acquisition.wait_for_log(session, record, lambda: None, AsyncMock())
        self.assertTrue(record['collector_idle_after_start'])
        self.assertEqual(len(record['samples_of_native_state']), 5)
        session.trigger.assert_not_called()

    async def test_active_error_stops_once_and_does_not_qualify_a_log(self):
        session = AsyncMock()
        session.trigger.return_value = (0, b'')
        record = {}
        values = [dict(state=state, error=8) for state in (3, 8, 0)]
        with patch.object(acquisition, 'status', new=AsyncMock(side_effect=values)), \
             patch.object(acquisition.asyncio, 'sleep', new=AsyncMock()), self.assertRaises(RuntimeError):
            await acquisition.wait_for_log(session, record, lambda: None, AsyncMock())
        self.assertTrue(record['collector_idle_after_start'])
        session.trigger.assert_awaited_once_with(acquisition.patch.STOP)

    def test_cleanup_requires_no_uncertain_start_or_owned_file(self):
        record = dict(final_login_level=0, marker_create_transmission_begun=True,
                      start_transmission_begun=True, collector_idle_after_start=True, marker_removed=True)
        self.assertTrue(trial.ready_for_cleanup(record))
        for key, changed in (('final_login_level', 2), ('collector_idle_after_start', False), ('marker_removed', False)):
            self.assertFalse(trial.ready_for_cleanup(dict(record, **{key: changed})))
        self.assertTrue(trial.ready_for_cleanup(dict(final_login_level=0, start_transmission_begun=False)))


if __name__ == '__main__':
    unittest.main(verbosity=2)
