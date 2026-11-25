"""Only a qualified, quiescent worker with no activation claim can be closed."""
from copy import deepcopy
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

from fastapi.testclient import TestClient
from .firmware_jobs import FirmwareJobs,PHASES,PHASE_PROTOCOL
from .firmware_inspection import FirmwareInspections
from .firmware_preflight import FirmwarePreflightCache
from .native_lease import NativeFileMutex
from .main import create_app
from .service import CompanionService
from .store import Store
from .test_firmware_jobs import NOW
from .test_firmware_preflight import capture
from .test_map_locations import MID,snapshot
from .test_map_location_service import Client

ROOT=Path(__file__).resolve().parents[2]


class PreActivationCloseTests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory(dir=ROOT/'app/private/test-workspaces');self.addCleanup(temp.cleanup)
        self.root=Path(temp.name);self.store=Store(self.root/'observations.sqlite3');self.jobs=FirmwareJobs(self.store)
        self.path=self.root/'native-activity.lock'
        cache=FirmwarePreflightCache(self.root/'preflight');cache.accept(snapshot(),capture(NOW))
        self.preflight=cache.view(snapshot(),now=NOW+timedelta(seconds=8))

    def make(self,phase='preflight',protocol=PHASE_PROTOCOL):
        job=self.jobs.review(snapshot(),str(uuid4()),'diagnostic',self.preflight,now=NOW+timedelta(seconds=8))
        claim=self.jobs.reserve(job['id'],job['revision'],safe_space=True,pico_detached=True,keep_stopped=True,now=NOW+timedelta(seconds=9))
        self.jobs.bind_worker(job['id'],claim['lease'],1234,now=NOW+timedelta(seconds=10),protocol=protocol)
        if phase:
            for item in PHASES:
                self.jobs.claim_phase(job['id'],claim['lease'],item)
                if item==phase:break
                self.jobs.complete_phase(job['id'],claim['lease'],item)
        return self.jobs.get(job['id']),claim['lease']

    def test_qualified_preflight_crash_closes_once_without_a_new_worker_or_verified_image(self):
        job,lease=self.make();before=deepcopy(job['steps'])
        self.assertTrue(job['can_close_before_activation'])
        with NativeFileMutex(self.path) as guard:
            closed=self.jobs.close_before_activation(job['id'],job['revision'],guard)
            self.assertEqual(self.jobs.close_before_activation(job['id'],job['revision'],guard),closed)
        self.assertEqual(closed['status'],'not_activated');self.assertEqual(closed['worker_attempts'],1)
        self.assertEqual(closed['steps'],before);self.assertNotIn('verified_image_sha256',closed)
        self.assertFalse(self.jobs.busy());self.assertFalse(closed['can_close_before_activation'])
        with self.assertRaises(ValueError):self.jobs.claim_phase(job['id'],lease,'sources')
        with self.assertRaises(ValueError):self.jobs.bind_worker(job['id'],lease,9999,protocol=PHASE_PROTOCOL)

    def test_active_worker_wrong_file_lease_and_stale_revision_cannot_close(self):
        job,_=self.make()
        with NativeFileMutex(self.path):
            other=NativeFileMutex(self.path);self.assertFalse(other.acquire())
            with self.assertRaises(ValueError):self.jobs.close_before_activation(job['id'],job['revision'],other)
        with NativeFileMutex(self.root/'wrong.lock') as wrong:
            with self.assertRaises(ValueError):self.jobs.close_before_activation(job['id'],job['revision'],wrong)
        with NativeFileMutex(self.path) as guard:
            with self.assertRaises(ValueError):self.jobs.close_before_activation(job['id'],0,guard)
        self.assertEqual(self.jobs.get(job['id'])['status'],'running')

    def test_any_stage_claim_blocks_closure_and_preserves_uncertain_ownership(self):
        job,lease=self.make('stage');self.jobs.fail(job['id'],lease,'connection_lost');job=self.jobs.get(job['id'])
        self.assertFalse(job['can_close_before_activation'])
        with NativeFileMutex(self.path) as guard:
            with self.assertRaises(ValueError):self.jobs.close_before_activation(job['id'],job['revision'],guard)
        self.assertEqual(self.jobs.get(job['id']),job);self.assertTrue(self.jobs.busy())

    def test_missing_legacy_protocol_stamp_cannot_close_a_started_job(self):
        job,_=self.make(protocol=None)
        self.assertFalse(job['can_close_before_activation'])
        with NativeFileMutex(self.path) as guard:
            with self.assertRaises(ValueError):self.jobs.close_before_activation(job['id'],job['revision'],guard)
        self.assertTrue(self.jobs.busy())

    def test_interrupted_read_becomes_terminal_when_pre_activation_job_is_closed(self):
        job,_=self.make('sources');inspections=FirmwareInspections(self.store)
        with NativeFileMutex(self.path) as guard:
            claim=inspections.begin(job['id'],str(uuid4()),job['revision'],guard,4321)
        job=self.jobs.get(job['id']);self.assertEqual(job['status'],'uncertain')
        with NativeFileMutex(self.path) as guard:self.jobs.close_before_activation(job['id'],job['revision'],guard)
        self.assertEqual(inspections.get(claim['inspection']['id'])['error'],'read_interrupted')
        self.assertFalse(self.jobs.busy())

    def test_api_is_explicit_serial_independent_and_does_not_call_hardware_or_launcher(self):
        from unittest.mock import Mock
        job,_=self.make();launcher=Mock();inspector=Mock()
        launcher.configured.return_value=True;inspector.configured.return_value=True
        service=CompanionService(self.store,client_factory=Client,firmware_launcher=launcher,firmware_inspection_bridge=inspector)
        self.addCleanup(service.close);service.connect('fixture','fixture')
        service.snapshot=deepcopy(service.snapshot);service.snapshot['mower']['serial_number']+=1
        browser=TestClient(create_app(service));target={'expected_mower_id':MID,'job_id':job['id'],'expected_revision':job['revision']}
        for _ in range(2):
            result=browser.post('/api/firmware-jobs/close-before-activation',json=target)
            self.assertEqual(result.status_code,200,result.text)
            self.assertEqual(result.json()['jobs'][0]['status'],'not_activated')
        launcher.launch.assert_not_called();inspector.capture.assert_not_called()
