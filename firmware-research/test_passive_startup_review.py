"""Causal review cannot replay an activation or accept an unexplained reboot."""
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch,AsyncMock
import passive_wireless_worker as host
import ram_worker_package as package

OBSERVED=package.PRIVATE/'passive-worker-diagnostic-20261030T044920025540Z'

class Review(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=package.PRIVATE)
        self.root=Path(self.tmp.name);self.run=self.root/'trial';self.run.mkdir()
        self.record=json.loads((OBSERVED/'result.json').read_text())
        shutil.copyfile(OBSERVED/'expected-after.bin',self.run/'expected-after.bin')
        for log in self.record['downloaded_logs']:
            name=log['name'].replace('/','__');shutil.copyfile(OBSERVED/name,self.run/name)
        self.write_record()
        (self.root/'passive-worker-diagnostic-attempt.json').write_text(json.dumps({'run':str(self.run)}))
        self.private=patch.object(host,'PRIVATE',self.root);self.private.start()
    def tearDown(self):self.private.stop();self.tmp.cleanup()
    def write_record(self):(self.run/'result.json').write_text(json.dumps(self.record))
    async def test_review_keeps_original_failure_and_only_retires_owned_stage(self):
        before=(self.run/'result.json').read_bytes()
        async def retire(run,spec,record,persist):
            self.assertEqual(run,self.run);self.assertEqual(spec['mode'],'diagnostic')
            (run/'stage-retirement-attempt.json').write_text(json.dumps({'run':str(run),'rpc':'4842/2'}))
            record.update(retirement_rpc_result=0,retirement_reply_bytes=0,stage_retirement_acknowledged=True,final_login_level='00');persist()
        with patch.object(host,'retire_owned_stage',new=AsyncMock(side_effect=retire)) as retire:
            self.assertEqual(await host.review_startup(self.run),0);retire.assert_awaited_once()
        self.assertEqual((self.run/'result.json').read_bytes(),before)
        host.reviewed_retirement(self.run,self.record)
    async def test_missing_ownership_or_restart_refused_before_ble(self):
        for key in ('stage_acknowledged','restart_transmission_begun','restart_frame_transmitted','usb_probe_absent'):
            original=self.record[key];self.record[key]=False;self.write_record()
            with self.assertRaises(RuntimeError):host.reviewable_trial(self.run)
            self.record[key]=original
    async def test_changed_log_and_prior_retirement_are_refused(self):
        name=self.record['downloaded_logs'][0]['name'].replace('/','__')
        before=(self.run/name).read_bytes();(self.run/name).write_bytes(b'changed')
        with self.assertRaises(ValueError):host.reviewable_trial(self.run)
        (self.run/name).write_bytes(before)
        (self.run/'stage-retirement-attempt.json').write_text('{}')
        with self.assertRaises(RuntimeError):host.reviewable_trial(self.run)
    async def test_review_envelope_requires_unchanged_original_and_acknowledged_logout(self):
        async def retire(run,spec,record,persist):
            (run/'stage-retirement-attempt.json').write_text(json.dumps({'run':str(run),'rpc':'4842/2'}))
            record.update(retirement_rpc_result=0,retirement_reply_bytes=0,stage_retirement_acknowledged=True,final_login_level='00')
        with patch.object(host,'retire_owned_stage',new=AsyncMock(side_effect=retire)):
            self.assertEqual(await host.review_startup(self.run),0)
        path=self.run/'startup-review-result.json';good=json.loads(path.read_text())
        for key,value in (('original_result_sha256','changed'),('stage_retirement_acknowledged',False),('final_login_level','02')):
            path.write_text(json.dumps(dict(good,**{key:value})))
            with self.assertRaises(RuntimeError):host.reviewed_retirement(self.run,self.record)
        path.write_text(json.dumps(good));self.record['battery_percent']=1;self.write_record()
        with self.assertRaises(RuntimeError):host.reviewed_retirement(self.run,self.record)

if __name__=='__main__':unittest.main(verbosity=2)
