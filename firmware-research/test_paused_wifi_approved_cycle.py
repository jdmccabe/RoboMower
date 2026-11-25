"""Approval order, failures and new-claim isolation; no real mower/firewall."""
from contextlib import ExitStack
from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import AsyncMock,Mock,patch

import paused_wifi_approved_cycle as host


class Sequence(unittest.TestCase):
    def run_case(self,fail=None):
        events=[]
        async def base(*args):
            events.append('baseline')
            if fail=='baseline':raise RuntimeError('wrong baseline')
        async def approve():
            events.append('approval')
            if fail=='approval':raise RuntimeError('denied')
        async def probe(rule,record):
            events.append('probe')
            if fail=='probe':raise RuntimeError('no callback')
            record['callback']={'status':'SERVICE_VERSION_PROBE_VERIFIED_CLEAN'}
        async def close():events.append('removed')
        def trial(mode):events.append(mode);return 1 if fail==mode else 0
        runner=Mock(trial=Mock(side_effect=trial))
        rule=Mock(start=AsyncMock(side_effect=approve),close=AsyncMock(side_effect=close))
        with patch.object(host,'adapter',return_value=runner),patch.object(host,'baseline_gate',side_effect=base),\
             patch.object(host.callback.host,'ScopedFirewall',return_value=rule),patch.object(host,'probe',side_effect=probe),\
             patch.object(host,'save'):
            record={};code=host.execute_cycle(record)
        return code,record,events

    def test_baseline_and_approval_precede_any_installation(self):
        code,record,events=self.run_case()
        self.assertEqual(code,0)
        self.assertEqual(events,['baseline','approval','diagnostic','probe','restore','removed'])

    def test_baseline_or_uac_failure_prevents_installation(self):
        for fail in ('baseline','approval'):
            code,record,events=self.run_case(fail)
            self.assertEqual(code,1);self.assertNotIn('diagnostic',events);self.assertEqual(events[-1],'removed')

    def test_failed_diagnostic_never_enters_callback_or_recovery(self):
        code,record,events=self.run_case('diagnostic')
        self.assertEqual(code,1);self.assertNotIn('probe',events);self.assertNotIn('restore',events)

    def test_failed_callback_preserves_state_for_explicit_restore_review(self):
        code,record,events=self.run_case('probe')
        self.assertEqual(code,1);self.assertNotIn('restore',events);self.assertTrue(record['firewall_removed'])

    def test_new_claim_root_reuses_exact_bytes_and_original_delivery_proof(self):
        runner=host.adapter();record={};kernel=runner.make_kernel(record)
        self.assertEqual(runner.PRIVATE,host.ROOT)
        self.assertEqual(kernel.PRIVATE,host.ROOT)
        for mode in host.install.SPECS:
            self.assertEqual(kernel.claim(mode),host.ROOT/(mode+'-attempt.json'))
            self.assertNotEqual(kernel.claim(mode),host.install.adapter().claim(mode))
            self.assertEqual(runner.bundle(mode,signed=True)['payload'],host.install.adapter().bundle(mode,signed=True)['payload'])
        runner.upload_proof()

    def test_borrowed_rule_requires_actual_live_receipt_and_exact_network(self):
        with tempfile.TemporaryDirectory(dir=host.install.PRIVATE) as temporary:
            root=Path(temporary);rule=Mock(run=root,process=Mock(poll=Mock(return_value=None)))
            (root/'firewall-state.json').write_text(json.dumps({'phase':'ready'}))
            (root/'test-config.json').write_text(json.dumps({'mode':'private-lan',**host.NETWORK}))
            host.approved_rule(rule,host.NETWORK)
            rule.process.poll.return_value=0
            with self.assertRaisesRegex(RuntimeError,'not active'):host.approved_rule(rule,host.NETWORK)
            rule.process.poll.return_value=None
            (root/'firewall-state.json').write_text(json.dumps({'phase':'removed'}))
            with self.assertRaisesRegex(RuntimeError,'differs'):host.approved_rule(rule,host.NETWORK)


if __name__ == '__main__':unittest.main(verbosity=2)
