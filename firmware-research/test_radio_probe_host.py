"""Validate the single-shot host workflow and exact native staged loader."""
from contextlib import asynccontextmanager
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

import radio_probe_trial as trial
from test_native_staged_loader import NativeBoot, RAM_ENTRY, RAM_STACK


def result(status=trial.FINISHED, phase=8, outcome=1, rom_phase=4, rx=152,
           schema=trial.patch.SCHEMA, snapshot=(0,) * 7, tx_started=2,
           rx_before_first_tx=0, deadline_phase=0, prefix=b''):
    return trial.patch.REPORT.pack(trial.patch.MAGIC, schema, status, phase, outcome, rom_phase,
                                   0, 17, 5, 0, rx, 611, *snapshot, tx_started,
                                   rx_before_first_tx, deadline_phase, len(prefix)) + prefix


class ProbeHostTests(unittest.IsolatedAsyncioTestCase):
    def test_only_exact_result_and_explicit_arm_are_admitted(self):
        trial.audit(trial.patch.RESULT, trial.patch.ARGUMENT, False)
        trial.audit(trial.patch.START, b'', True)
        for op, data, allowed in ((trial.patch.START, b'', False), (trial.patch.START, b'x', True),
                                   (trial.patch.RESULT, b'\0' * 4, False), ((6154, 1), b'', True),
                                   ((4842, 1), b'', True), ((4562, 0), b'', True)):
            with self.assertRaises(RuntimeError):
                trial.audit(op, data, allowed)

    def test_only_a_valid_terminal_rom_reply_passes(self):
        self.assertTrue(trial.decode(result())['security_info_verified'])
        self.assertFalse(trial.decode(result(status=trial.IDLE, phase=0, outcome=0, rom_phase=0,
                                             rx=0, tx_started=0))['security_info_verified'])
        fault = (5, 0x80, 0x10, 0x21, 907, 45, 3)
        report = trial.decode(result(outcome=4, rom_phase=1, snapshot=fault, tx_started=1))
        self.assertFalse(report['security_info_verified'])
        self.assertEqual(tuple(report[key] for key in trial.SNAPSHOT_FIELDS), fault)
        for invalid in (result()[:-1], result(phase=5), result(rx=1025), result(status=9), result(schema=2),
                        result(outcome=4), result(snapshot=fault), result(outcome=3, rom_phase=8),
                        result(outcome=4, snapshot=(5, 0x80, 0x10, 0x40, 907, 45, 3))):
            with self.assertRaises(RuntimeError):
                trial.decode(invalid)

    def test_deadline_prefix_is_bounded_and_tx_completion_is_qualified(self):
        options = dict(outcome=3, rom_phase=8, rx=117, tx_started=1, rx_before_first_tx=117, deadline_phase=1)
        prefix = bytes(range(117))
        sent = result(**options, snapshot=(5, 0xc0, 0, 0, 907, 0, 1), prefix=prefix)
        report = trial.decode(sent)
        self.assertTrue(report['tx_completed_at_deadline'])
        self.assertFalse(report['security_info_verified'])
        self.assertEqual(bytes.fromhex(report['rx_prefix_hex']), prefix)
        stalled = result(**options, snapshot=(5, 0x80, 0, 0, 864, 12, 3), prefix=bytes(range(128)))
        self.assertFalse(trial.decode(stalled)['tx_completed_at_deadline'])
        for invalid in (sent[:-1], sent + b'\0', result(**options, snapshot=(1, 0xc0, 0, 0, 907, 0, 1), prefix=prefix),
                        result(**options, snapshot=(5, 0xc0, 0, 0, 864, 0, 1), prefix=bytes(129)),
                        result(outcome=3, rom_phase=8, deadline_phase=1, tx_started=0,
                               snapshot=(5, 0xc0, 0, 0, 907, 0, 1), prefix=prefix)):
            with self.assertRaises(RuntimeError):
                trial.decode(invalid)

    def test_offline_default_and_missing_authorization_never_open_live_work(self):
        with patch.object(trial, 'adapter', side_effect=AssertionError('Unexpected live action')):
            self.assertEqual(trial.main([]), 0)
            with self.assertRaisesRegex(RuntimeError, 'Owner authorization'):
                trial.main(['--run', '--owner-ready', '--pico-detached'])

    def test_native_loader_enters_both_exact_workers(self):
        runner = trial.adapter()
        for mode in trial.SPECS:
            spec = runner.bundle(mode)
            loader = NativeBoot(spec['header'] + spec['payload'])
            loader.run()
            self.assertEqual(loader.entered, {'entry': RAM_ENTRY, 'msp': RAM_STACK})
            self.assertEqual(bytes(loader.cpu.mem_read(0x20000000, len(spec['payload']))), spec['payload'])
        self.assertEqual(runner.bundle('restore')['after_sha'], trial.BASE_SHA)

    async def test_lost_result_reply_is_not_replayed(self):
        link = {'final_login_level': 0}
        record = {'return_link': link}
        opened = Mock()

        @asynccontextmanager
        async def connection(*_):
            opened()
            yield object(), link

        with patch.object(trial, 'connection', connection), patch.object(trial, 'authenticate', new=AsyncMock()), \
             patch.object(trial, 'rpc', new=AsyncMock(side_effect=TimeoutError('Ambiguous read'))):
            with self.assertRaises(TimeoutError):
                await trial.readback({'target': b''}, object(), record, lambda: None)
        opened.assert_called_once()
        self.assertTrue(record['result_transmission_begun'])
        self.assertNotIn('ready_for_exact_restore', record)

    def test_restore_waits_for_terminal_probe_and_proof(self):
        for proved in (False, True):
            runner = SimpleNamespace(main=Mock(return_value=0))
            record = {'ready_for_exact_restore': proved, 'rom_response_verified': False}
            with patch.object(trial, 'preparation'), patch.object(trial, 'adapter', return_value=runner), \
                 patch.object(trial, 'run_capture', return_value=record):
                if proved:
                    self.assertEqual(trial.main(['--run', *trial.FLAGS]), 2)
                    self.assertEqual(runner.main.call_args.args[0][:3], ['--execute', '--mode', 'restore'])
                else:
                    with self.assertRaisesRegex(RuntimeError, 'Preserve probe state'):
                        trial.main(['--run', *trial.FLAGS])
                    self.assertEqual(runner.main.call_count, 2)


if __name__ == '__main__':
    unittest.main(verbosity=2)
