"""Inspecting an interrupted job never grants permission to replay activation."""
from copy import deepcopy
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4
from unittest.mock import Mock,patch
import subprocess
from fastapi.testclient import TestClient
from .main import create_app
from .service import CompanionService
from .test_map_location_service import Client

from .firmware_inspection import FirmwareInspections,NativeFirmwareInspectionBridge
from .firmware_jobs import FirmwareJobs
from .firmware_preflight import FirmwarePreflightCache
from .native_lease import NativeFileMutex
from .store import Store
from .test_firmware_jobs import NOW
from .test_firmware_preflight import capture
from .test_map_locations import MID,snapshot

ROOT=Path(__file__).resolve().parents[2]


class InspectionTests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory(dir=ROOT/'app/private/test-workspaces');self.addCleanup(temp.cleanup)
        self.root=Path(temp.name);self.store=Store(self.root/'observations.sqlite3')
        self.jobs=FirmwareJobs(self.store);self.inspections=FirmwareInspections(self.store)
        cache=FirmwarePreflightCache(self.root/'preflight');cache.accept(snapshot(),capture(NOW))
        self.preflight=cache.view(snapshot(),now=NOW+timedelta(seconds=8))
        job=self.jobs.review(snapshot(),str(uuid4()),'diagnostic',self.preflight,now=NOW+timedelta(seconds=8))
        claim=self.jobs.reserve(job['id'],job['revision'],safe_space=True,pico_detached=True,keep_stopped=True,now=NOW+timedelta(seconds=9))
        self.id=job['id'];self.lease=claim['lease'];self.jobs.bind_worker(self.id,self.lease,1234,now=NOW+timedelta(seconds=10))
        self.jobs.claim_phase(self.id,self.lease,'preflight');self.path=self.root/'native-activity.lock'

    def begin(self,guard,nonce=None):
        return self.inspections.begin(self.id,nonce or str(uuid4()),self.jobs.get(self.id)['revision'],guard,4321,now=NOW+timedelta(seconds=11))

    def test_os_lease_is_required_and_active_worker_cannot_be_inspected(self):
        with self.assertRaises(ValueError):self.begin(NativeFileMutex(self.path))
        with NativeFileMutex(self.path):
            other=NativeFileMutex(self.path);self.assertFalse(other.acquire())
            with self.assertRaises(ValueError):self.begin(other)
        self.assertEqual(self.jobs.get(self.id)['status'],'running')

    def test_one_claim_cannot_capture_twice_and_token_is_private(self):
        nonce=str(uuid4());revision=self.jobs.get(self.id)['revision']
        with NativeFileMutex(self.path) as guard:
            claim=self.inspections.begin(self.id,nonce,revision,guard,4321,now=NOW+timedelta(seconds=11))
            self.assertTrue(claim['claimed']);self.assertTrue(claim['token'])
            repeated=self.inspections.begin(self.id,nonce,revision,guard,4321,now=NOW+timedelta(seconds=12))
            self.assertFalse(repeated['claimed']);self.assertIsNone(repeated['token'])
        self.assertNotIn(claim['token'],str(self.inspections.view(self.id)))
        self.assertNotIn('token_sha256',str(self.inspections.view(self.id)))
        self.assertEqual(self.jobs.get(self.id)['status'],'uncertain');self.assertTrue(self.jobs.busy())

    def test_complete_target_match_keeps_installer_state_unknown_and_job_unresolved(self):
        with NativeFileMutex(self.path) as guard:
            claim=self.begin(guard);record=capture(NOW+timedelta(seconds=12),image='diagnostic')
            self.inspections.complete(claim['inspection']['id'],claim['token'],record,guard,now=NOW+timedelta(seconds=19))
        view=self.inspections.view(self.id);summary=view['latest_capture']['summary']
        self.assertEqual(summary['image_relation'],'target');self.assertEqual(summary['blocks_checked'],128)
        self.assertEqual(summary['installer_state'],'unverified');self.assertFalse(summary['job_released'])
        self.assertEqual(self.jobs.get(self.id)['status'],'uncertain');self.assertTrue(self.jobs.busy())
        with self.assertRaises(ValueError):self.jobs.bind_worker(self.id,self.lease,9999)

    def test_wrong_identity_bad_token_and_incomplete_image_cannot_be_accepted(self):
        with NativeFileMutex(self.path) as guard:
            claim=self.begin(guard);record=capture(NOW+timedelta(seconds=12))
            with self.assertRaises(ValueError):self.inspections.complete(claim['inspection']['id'],'wrong',record,guard)
            for field in ('serial','blocks','source','budget'):
                bad=deepcopy(record)
                if field=='serial':bad['identity']['serial_number']+=1
                if field=='blocks':bad['blocks'].pop()
                if field=='source':bad['reader_sha256']='0'*64
                if field=='budget':bad['unexpected_padding']='x'*(512*1024)
                with self.assertRaises(ValueError):self.inspections.complete(claim['inspection']['id'],claim['token'],bad,guard)
        self.assertIsNone(self.inspections.view(self.id)['latest_capture']);self.assertTrue(self.jobs.busy())

    def test_failed_and_interrupted_inspections_preserve_previous_valid_capture(self):
        with NativeFileMutex(self.path) as guard:
            first=self.begin(guard);self.inspections.complete(first['inspection']['id'],first['token'],capture(NOW+timedelta(seconds=12)),guard,now=NOW+timedelta(seconds=19))
            second=self.begin(guard);self.inspections.fail(second['inspection']['id'],second['token'],'read_failed',guard,now=NOW+timedelta(seconds=20))
            third=self.begin(guard)
        # A new explicit request obtains the released OS lease after the old reader died.
        with NativeFileMutex(self.path) as guard:fourth=self.begin(guard)
        self.assertEqual(self.inspections.get(third['inspection']['id'])['error'],'read_interrupted')
        view=self.inspections.view(self.id)
        self.assertEqual(view['latest_capture']['id'],first['inspection']['id'])
        self.assertEqual(view['latest_attempt']['id'],fourth['inspection']['id'])

    def test_low_battery_and_changed_state_are_captured_without_claiming_readiness(self):
        with NativeFileMutex(self.path) as guard:
            first=self.begin(guard)
            self.inspections.complete(first['inspection']['id'],first['token'],capture(NOW+timedelta(seconds=12),battery=24),guard,now=NOW+timedelta(seconds=19))
            low=self.inspections.view(self.id)['latest_capture']['summary']
            self.assertEqual(low['image_relation'],'not_checked');self.assertEqual(low['blocks_checked'],0)
            next_claim=self.begin(guard);changed=capture(NOW+timedelta(seconds=12))
            # Paused (5) is an admitted state. Exercise a transition to
            # actual operation (6), which must still fail the second check.
            changed['after']['queries'][1]['values']['mowerState']['value']=6
            self.inspections.complete(next_claim['inspection']['id'],next_claim['token'],changed,guard,now=NOW+timedelta(seconds=19))
        summary=self.inspections.view(self.id)['latest_capture']['summary']
        self.assertEqual(summary['image_relation'],'before');self.assertFalse(summary['conditions_passed'])

    def test_stale_job_revision_wrong_lease_path_and_terminal_job_are_rejected(self):
        with NativeFileMutex(self.path) as guard:
            with self.assertRaises(ValueError):self.inspections.begin(self.id,str(uuid4()),0,guard,4321,now=NOW)
        with NativeFileMutex(self.root/'wrong.lock') as guard:
            with self.assertRaises(ValueError):self.begin(guard)
        self.jobs.fail(self.id,self.lease,'preflight_failed')
        with NativeFileMutex(self.path) as guard:
            with self.assertRaises(ValueError):self.begin(guard)


class InspectionApiTests(unittest.TestCase):
    def setUp(self):
        InspectionTests.setUp(self)
        owner=self
        class Bridge:
            calls=0
            def configured(self,snapshot):return True
            def capture(self,snapshot,job,nonce):
                self.calls+=1
                with NativeFileMutex(owner.path) as guard:
                    claim=owner.inspections.begin(job['id'],nonce,job['revision'],guard,4321,now=NOW+timedelta(seconds=11))
                    if claim['claimed']:
                        owner.inspections.complete(nonce,claim['token'],capture(NOW+timedelta(seconds=12)),guard,now=NOW+timedelta(seconds=19))
        self.bridge=Bridge();self.service=CompanionService(self.store,client_factory=Client,firmware_inspection_bridge=self.bridge)
        self.addCleanup(self.service.close);self.service.connect('fixture','fixture')
        self.browser=TestClient(create_app(self.service))

    def target(self):return {'expected_mower_id':MID,'job_id':self.id,'expected_revision':self.jobs.get(self.id)['revision'],'request_id':str(uuid4())}

    def test_cached_get_is_passive_and_repeated_explicit_inspection_captures_once(self):
        report=self.browser.get('/api/firmware-jobs',params={'expected_mower_id':MID})
        self.assertEqual(report.status_code,200);self.assertEqual(self.bridge.calls,0)
        self.assertIsNone(report.json()['jobs'][0]['inspections']['latest_capture'])
        target=self.target()
        for _ in range(2):
            result=self.browser.post('/api/firmware-jobs/inspect',json=target)
            self.assertEqual(result.status_code,200,result.text)
            row=result.json()['jobs'][0]
            self.assertEqual(row['status'],'uncertain')
            self.assertEqual(row['inspections']['latest_capture']['summary']['image_relation'],'before')
        self.assertEqual(self.bridge.calls,1)

    def test_wrong_mower_extra_rpc_pin_and_busy_worker_cannot_capture(self):
        target=self.target()
        for change in ({'expected_mower_id':'other'},{'pin':'1234'},{'operation':[4842,2]},{'expected_revision':True}):
            self.assertIn(self.browser.post('/api/firmware-jobs/inspect',json={**target,**change}).status_code,(400,422))
        self.assertEqual(self.bridge.calls,0)
        with NativeFileMutex(self.path):
            result=self.browser.post('/api/firmware-jobs/inspect',json=target)
            self.assertEqual(result.status_code,502,result.text)
        self.assertEqual(self.jobs.get(self.id)['status'],'running')
        self.assertIsNone(self.inspections.view(self.id)['latest_attempt'])

    def test_replaced_serial_for_same_cloud_id_cannot_inspect_historical_hardware(self):
        self.service.snapshot=deepcopy(self.service.snapshot)
        self.service.snapshot['mower']['serial_number']+=1
        result=self.browser.post('/api/firmware-jobs/inspect',json=self.target())
        self.assertEqual(result.status_code,400,result.text)
        self.assertEqual(self.bridge.calls,0)

    def test_replaced_serial_does_not_prevent_canceling_an_unstarted_historical_review(self):
        old=self.jobs.review(snapshot(),str(uuid4()),'diagnostic',self.preflight,now=NOW+timedelta(seconds=8))
        self.service.snapshot=deepcopy(self.service.snapshot);self.service.snapshot['mower']['serial_number']+=1
        result=self.browser.post('/api/firmware-jobs/cancel-unstarted',json={'expected_mower_id':MID,'job_id':old['id'],'expected_revision':old['revision']})
        self.assertEqual(result.status_code,200,result.text)
        self.assertEqual(self.jobs.get(old['id'])['status'],'not_activated');self.assertEqual(self.bridge.calls,0)

    def test_reader_bridge_uses_fixed_child_and_releases_local_lock_on_timeout(self):
        bridge=NativeFirmwareInspectionBridge(self.store,self.service.location_bridge)
        job=self.jobs.get(self.id);nonce=str(uuid4())
        with patch.object(bridge,'configured',return_value=True),patch('app.server.firmware_inspection.subprocess.run',
            return_value=Mock(returncode=0,stdout='{"inspection_id":"'+nonce+'","status":"captured"}')) as run:
            bridge.capture(self.service.snapshot,job,nonce)
            command=run.call_args.args[0]
            self.assertEqual(command[2],str(bridge.script));self.assertEqual(command[command.index('--job')+1],self.id)
            self.assertEqual(command[command.index('--request')+1],nonce)
            self.assertNotIn('--address',command);self.assertNotIn('--mode',command);self.assertNotIn('--pin',command)
            self.assertEqual(run.call_args.kwargs['timeout'],120)
        with patch.object(bridge,'configured',return_value=True),patch('app.server.firmware_inspection.subprocess.run',side_effect=subprocess.TimeoutExpired('read-only fixture',120)):
            with self.assertRaises(RuntimeError):bridge.capture(self.service.snapshot,job,str(uuid4()))
        self.assertTrue(bridge.lock.acquire(blocking=False));bridge.lock.release()
