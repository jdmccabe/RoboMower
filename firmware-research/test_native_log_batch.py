"""Offline batch handoff and interruption boundary tests. No radio or PIN."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import native_log_batch as b
from ble_status import frame
from record_json import save

class BatchTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.run=self.root/'execution'/'one';self.run.mkdir(parents=True)
        self.image=b.h.package.assets('diagnostic')['after']
        self.record=dict(status=b.SUCCESS,mode='diagnostic',before_sha256=b.h.package.INSTALL_BEFORE_SHA,
            after_sha256=b.h.package.TARGET_SHA,release_sha256=b.h.release.digest(b.h.release.release.RELEASE),
            source_sha256=b.h.package.digest(b.__file__),stage_acknowledged=True,cycle_acknowledged=True,
            retirement_acknowledged=True,exact_image_and_stable_minute_verified=True,post_link_close_verified=True,
            stable_versions=['observed']*12,motion_requests=0,settings_requests=0,encryption_added=False,
            post_transport=dict(channel=7,close_link_response=frame(0,b'\3\1'+(7).to_bytes(4,'little'),linked=0).hex()),
            after_blocks=[dict(offset=i,sha256=sha256(self.image[i:i+0x4000]).hexdigest()) for i in range(0,0x200000,0x4000)])
        self.patcher=patch.object(b.h.package,'PRIVATE',self.root);self.patcher.start();self.addCleanup(self.patcher.stop)
        save(self.run/'result.json',self.record);self.calls=[]
    def read(self,path):
        self.calls.append('read');path.mkdir(parents=True);save(path/'result.json',dict(status='synthetic'))
        return 0
    def activate(self,*args):
        self.calls.append('activate');self.assertEqual(args[1],self.image)
        return dict(activated=True,restart_pc_service_required=True)
    def test_proven_install_runs_one_read_then_one_local_activation_without_another_pin(self):
        receipt=b.finish(self.run,read_once=self.read,activate=self.activate)
        self.assertEqual(self.calls,['read','activate'])
        self.assertEqual(receipt['status'],'BATCH_IMAGE_AND_PLAN_VERIFIED_PC_SERVICE_RELOAD_PENDING')
        self.assertEqual(receipt['pin_requests'],0)
        self.assertEqual(json.loads((self.run/'result.json').read_bytes()),self.record)
        with self.assertRaises(FileExistsError):
            # A new read path would otherwise be possible; the durable claim still blocks it.
            (self.root/'reads'/'batch-one'/'result.json').unlink()
            (self.root/'reads'/'batch-one').rmdir()
            b.finish(self.run,read_once=self.read,activate=self.activate)
        self.assertEqual(self.calls,['read','activate'])
    def test_uncertain_read_stops_without_activation_or_reinstall(self):
        def fail(path):self.calls.append('read');return 1
        result=b.finish(self.run,read_once=fail,activate=self.activate)
        self.assertEqual(self.calls,['read'])
        self.assertEqual(result['status'],'BATCH_HANDOFF_STOPPED_REVIEW_REQUIRED_NO_REPLAY')
        with self.assertRaises(FileExistsError):b.finish(self.run,read_once=fail,activate=self.activate)
    def test_activation_rejection_preserves_read_receipt_and_never_replays(self):
        def fail(*args):self.calls.append('activate');raise ValueError('modeled stale plan')
        result=b.finish(self.run,read_once=self.read,activate=fail)
        self.assertIn('STOPPED',result['status']);self.assertEqual(self.calls,['read','activate'])
        self.assertTrue((self.root/'reads'/'batch-one'/'result.json').exists())
    def test_crash_after_claim_cannot_repeat_hardware_handoff(self):
        def crash(path):self.calls.append('read');raise KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt):b.finish(self.run,read_once=crash,activate=self.activate)
        with self.assertRaises(FileExistsError):b.finish(self.run,read_once=self.read,activate=self.activate)
        self.assertEqual(self.calls,['read'])
    def test_failure_missing_retirement_or_wrong_image_stops_before_claim_and_read(self):
        for field,value in [('status','uncertain'),('retirement_acknowledged',False),('cycle_acknowledged',False),
                            ('after_sha256','0'*64),('source_sha256','0'*64),('settings_requests',1)]:
            record={**self.record,field:value};save(self.run/'result.json',record)
            with self.subTest(field=field),self.assertRaises(ValueError):b.finish(self.run,read_once=self.read,activate=self.activate)
        self.assertEqual(self.calls,[]);self.assertFalse((self.run/'batch-handoff-claim.json').exists())
    def test_bad_close_channel_or_one_wrong_block_prevents_handoff(self):
        for mutation in ('channel','block'):
            record=deepcopy(self.record)
            if mutation=='channel':record['post_transport']['channel']=8
            else:record['after_blocks'][127]['sha256']='0'*64
            save(self.run/'result.json',record)
            with self.subTest(mutation=mutation),self.assertRaises(ValueError):b.finish(self.run,read_once=self.read,activate=self.activate)
        self.assertEqual(self.calls,[])
    def test_read_only_result_or_wrong_directory_cannot_be_treated_as_install(self):
        with self.assertRaises(ValueError):b.finish(self.root,read_once=self.read,activate=self.activate)
    def test_form_binds_the_complete_batch_helper(self):
        with patch.object(b.h.host,'__file__'),patch.object(b.h.install,'__file__'),patch.object(b.h.update,'__file__'),patch.object(b.h.host,'execute_form'),patch.object(b.h.install,'FixedPackageFiles'),patch.object(b.h.install,'transfer'):
            b.configure()
            self.assertEqual(b.h.install.__file__,b.__file__)
            self.assertEqual(b.h.update.__file__,b.__file__)
            self.assertIs(b.h.host.execute_form,b.execute_form)

    def test_form_timeout_does_not_relaunch_or_terminate_uncertain_helper(self):
        from types import SimpleNamespace
        import subprocess
        writes=[];closes=[]
        process=SimpleNamespace(stdin=SimpleNamespace(write=writes.append,close=lambda:closes.append(True)),
            wait=lambda **kwargs:(_ for _ in ()).throw(subprocess.TimeoutExpired('fixed helper',2100)))
        with patch.object(b.h.update,'RUN',self.run),patch.object(b.h.update,'target',return_value=({'mode':'diagnostic'},self.run)),\
             patch.object(b.subprocess,'Popen',return_value=process) as launch,patch.object(b.h.update.form,'STATE',{}) as state,\
             patch.object(b.h.update.form,'save_state'):
            b.execute_form('0000')
            self.assertEqual(launch.call_count,1);self.assertEqual(writes,['0000\n']);self.assertEqual(closes,[True])
            self.assertNotIn('0000',str(launch.call_args));self.assertEqual(state['phase'],'launcher_review_required')
    def test_form_reports_handoff_receipt_separately_from_installation(self):
        from types import SimpleNamespace
        process=SimpleNamespace(stdin=SimpleNamespace(write=lambda _:None,close=lambda:None),wait=lambda **_:0)
        save(self.run/'batch-handoff.json',dict(status='BATCH_IMAGE_AND_PLAN_VERIFIED_PC_SERVICE_RELOAD_PENDING'))
        with patch.object(b.h.update,'RUN',self.run),patch.object(b.h.update,'target',return_value=({'mode':'diagnostic'},self.run)),\
             patch.object(b.subprocess,'Popen',return_value=process),patch.object(b.h.update.form,'STATE',{}) as state,\
             patch.object(b.h.update.form,'save_state'):
            b.execute_form('0000')
            self.assertEqual(state['status'],'BATCH_IMAGE_AND_PLAN_VERIFIED_PC_SERVICE_RELOAD_PENDING')
    def test_changed_batch_source_blocks_the_entry_point_before_hardware(self):
        with patch.object(b,'BATCH',self.root),patch.object(b.h.release,'verify_release',return_value={}):
            record=dict(status='BATCH_OFFLINE_QUALIFIED_NOT_INSTALLED',hardware_contacted=False,
                target_sha256=b.h.package.TARGET_SHA,release_sha256=b.h.release.digest(b.h.release.release.RELEASE),
                source_sha256={name:b.h.package.digest(b.h.package.ROOT/name) for name in b.SOURCES},proof_sha256={})
            record['source_sha256']['native_log_batch.py']='0'*64;save(self.root/'qualification.json',record)
            with self.assertRaises(ValueError):b.verify_batch()

if __name__=='__main__':unittest.main()
