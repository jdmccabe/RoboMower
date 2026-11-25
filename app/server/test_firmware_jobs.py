"""Install phases are durable, device-bound and never granted twice."""
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timedelta,timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from uuid import uuid4
from unittest.mock import patch

from fastapi.testclient import TestClient

from .firmware_jobs import FirmwareJobs,PHASES
from .firmware_preflight import FirmwarePreflightCache,contract
from .store import Store
from .test_firmware_preflight import capture
from .test_map_locations import MID,SERIAL,snapshot
from .main import create_app
from .service import CompanionService
from .test_map_location_service import Client

ROOT=Path(__file__).resolve().parents[2]
NOW=datetime(2026,11,12,23,0,tzinfo=timezone.utc)


class FirmwareJobTests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory(dir=ROOT/'app/private/test-workspaces');self.addCleanup(temp.cleanup)
        self.root=Path(temp.name);self.store=Store(self.root/'observations.sqlite3');self.jobs=FirmwareJobs(self.store)
        cache=FirmwarePreflightCache(self.root/'preflight');cache.accept(snapshot(),capture(NOW))
        self.preflight=cache.view(snapshot(),now=NOW+timedelta(seconds=8))

    def review(self,nonce=None):
        return self.jobs.review(snapshot(),nonce or str(uuid4()),'diagnostic',self.preflight,now=NOW+timedelta(seconds=8))

    def reserve(self,job):
        return self.jobs.reserve(job['id'],job['revision'],safe_space=True,pico_detached=True,keep_stopped=True,now=NOW+timedelta(seconds=9))

    def running(self):
        job=self.review();claim=self.reserve(job)
        self.jobs.bind_worker(job['id'],claim['lease'],1234,now=NOW+timedelta(seconds=10))
        return job,claim['lease']

    def test_repeated_review_or_start_never_allocates_another_worker(self):
        nonce=str(uuid4());job=self.review(nonce)
        self.assertEqual(self.review(nonce),job)
        claim=self.reserve(job);self.assertTrue(claim['claimed']);self.assertTrue(claim['lease'])
        again=self.reserve(job)
        self.assertFalse(again['claimed']);self.assertIsNone(again['lease'])
        self.assertEqual(self.jobs.get(job['id'])['worker_attempts'],1)
        self.assertNotIn(claim['lease'],str(self.jobs.get(job['id'])))

    def test_review_rejects_stale_weak_or_wrong_identity_evidence(self):
        for change in ('stale','image','mower','gate','schema'):
            sample=deepcopy(self.preflight)
            if change=='stale':sample['freshness']='stale'
            elif change=='image':sample['image']['matched']='diagnostic'
            elif change=='mower':sample['mower_id']='other'
            elif change=='gate':sample['gates'][0]['passed']=False
            else:sample['main_version']='other'
            with self.assertRaises(ValueError,msg=change):self.jobs.review(snapshot(),str(uuid4()),'diagnostic',sample,now=NOW+timedelta(seconds=8))
        with self.assertRaises(ValueError):self.jobs.review(snapshot(),'bad-id','diagnostic',self.preflight,now=NOW)

    def test_one_active_job_survives_new_store_and_cannot_be_stolen(self):
        first=self.review();second=self.review();claim=self.reserve(first)
        other=FirmwareJobs(Store(self.store.path))
        self.assertTrue(other.busy())
        self.assertEqual(other.get(first['id'])['status'],'reserved')
        with self.assertRaises(ValueError):self.reserve(second)
        with self.assertRaises(ValueError):other.bind_worker(first['id'],'wrong-token',4567,now=NOW)
        self.assertEqual(other.get(first['id'])['worker_attempts'],1)
        self.jobs.bind_worker(first['id'],claim['lease'],1234,now=NOW+timedelta(seconds=10))
        with self.assertRaises(ValueError):other.bind_worker(first['id'],claim['lease'],4567,now=NOW)

    def test_changed_package_contract_cannot_activate_an_older_review(self):
        job=self.review();changed=deepcopy(contract())
        changed['packages']['diagnostic']['after_sha256']='0'*64
        with patch('app.server.firmware_jobs.contract',return_value=changed):
            with self.assertRaises(ValueError):self.reserve(job)
        self.assertEqual(self.jobs.get(job['id'])['status'],'review')

    def test_phase_claim_is_consumed_before_work_and_cannot_be_replayed(self):
        job,lease=self.running()
        step=self.jobs.claim_phase(job['id'],lease,PHASES[0]);self.assertTrue(step['claimed'])
        repeated=self.jobs.claim_phase(job['id'],lease,PHASES[0]);self.assertFalse(repeated['claimed'])
        with self.assertRaises(ValueError):self.jobs.claim_phase(job['id'],lease,PHASES[1])
        self.jobs.complete_phase(job['id'],lease,PHASES[0])
        self.assertFalse(self.jobs.claim_phase(job['id'],lease,PHASES[0])['claimed'])
        self.assertTrue(self.jobs.claim_phase(job['id'],lease,PHASES[1])['claimed'])

    def test_failure_after_activation_claim_stays_unresolved_across_restart(self):
        job,lease=self.running()
        for phase in PHASES[:PHASES.index('stage')]:
            self.jobs.claim_phase(job['id'],lease,phase);self.jobs.complete_phase(job['id'],lease,phase)
        self.jobs.claim_phase(job['id'],lease,'stage')
        result=self.jobs.fail(job['id'],lease,'connection_lost')
        self.assertEqual(result['status'],'uncertain')
        other=FirmwareJobs(Store(self.store.path));self.assertTrue(other.busy())
        self.assertEqual(other.get(job['id'])['status'],'uncertain')
        with self.assertRaises(ValueError):other.cancel_unstarted(job['id'],result['revision'])
        self.assertFalse(other.claim_phase(job['id'],lease,'stage')['claimed'])

    def test_failure_before_stage_is_not_activated_and_releases_ownership(self):
        job,lease=self.running();self.jobs.claim_phase(job['id'],lease,'preflight')
        result=self.jobs.fail(job['id'],lease,'preflight_failed')
        self.assertEqual(result['status'],'not_activated');self.assertFalse(self.jobs.busy())
        self.assertTrue(self.reserve(self.review())['claimed'])

    def test_only_unlaunched_reservation_can_be_cancelled(self):
        job=self.review();claim=self.reserve(job);current=self.jobs.get(job['id'])
        cancelled=self.jobs.cancel_unstarted(job['id'],current['revision'])
        self.assertEqual(cancelled['status'],'not_activated');self.assertFalse(self.jobs.busy())
        with self.assertRaises(ValueError):self.jobs.bind_worker(job['id'],claim['lease'],1234,now=NOW)
        running,lease=self.running()
        with self.assertRaises(ValueError):self.jobs.cancel_unstarted(running['id'],self.jobs.get(running['id'])['revision'])

    def test_reservation_rejects_an_expired_review_or_a_backward_clock(self):
        job=self.review()
        for at in (NOW,NOW+timedelta(minutes=16)):
            with self.assertRaises(ValueError):self.jobs.reserve(job['id'],job['revision'],safe_space=True,
                pico_detached=True,keep_stopped=True,now=at)
        self.assertEqual(self.jobs.get(job['id'])['worker_attempts'],0)

    def test_active_firmware_job_blocks_new_commands_but_preserves_duplicate_history(self):
        command={'id':str(uuid4()),'mower_id':MID,'created_at':NOW.isoformat(),'kind':'Start','params':{},'status':'accepted'}
        self.store.claim_command(command);job=self.review();self.reserve(job)
        self.assertFalse(self.store.claim_command(command)[0])
        with self.assertRaises(ValueError):self.store.claim_command({**command,'id':str(uuid4())})

    def test_pending_command_prevents_firmware_reservation(self):
        self.store.claim_command({'id':str(uuid4()),'mower_id':MID,'created_at':NOW.isoformat(),'kind':'Start','params':{},'status':'submitting'})
        with self.assertRaises(ValueError):self.reserve(self.review())
        self.assertFalse(self.jobs.busy())

    def test_interactive_pause_remains_available_but_automatic_actions_do_not(self):
        job=self.review();self.reserve(job)
        pause={'id':str(uuid4()),'mower_id':MID,'created_at':NOW.isoformat(),'kind':'Pause','params':{},'status':'preparing'}
        self.assertTrue(self.store.claim_command(pause)[0])
        self.store.update_command(pause['id'],status='submitting')
        self.store.update_command(pause['id'],status='accepted')
        with self.assertRaises(ValueError):self.store.claim_command({**pause,'id':str(uuid4()),'automation_revision':0})
        another={**pause,'id':str(uuid4())};self.store.claim_command(another)
        self.assertFalse(self.store.begin_automated_submission(another['id'],0,{}))
        self.assertEqual(self.store.command(another['id'],MID)['status'],'not_sent')

    def test_simultaneous_reservations_across_store_instances_have_one_owner(self):
        first,second=self.review(),self.review();barrier=threading.Barrier(2)
        def reserve(job):
            jobs=FirmwareJobs(Store(self.store.path));barrier.wait(timeout=5)
            try:return jobs.reserve(job['id'],job['revision'],safe_space=True,pico_detached=True,keep_stopped=True,now=NOW+timedelta(seconds=9))['claimed']
            except ValueError:return False
        with ThreadPoolExecutor(max_workers=2) as workers:results=list(workers.map(reserve,(first,second)))
        self.assertEqual(sorted(results),[False,True])

    def test_history_api_is_passive_mower_bound_and_hides_the_lease(self):
        job=self.review();claim=self.reserve(job)
        service=CompanionService(self.store,Client);self.addCleanup(service.close)
        with TestClient(create_app(service)) as browser:
            target={'expected_mower_id':MID}
            self.assertEqual(browser.get('/api/firmware-jobs',params=target).json()['status'],'not_connected')
            browser.post('/api/connect',json={'key':'fixture','secret':'fixture'});service.vault.forget()
            with patch.object(service.firmware_preflight_bridge,'capture',side_effect=AssertionError('hardware')):
                result=browser.get('/api/firmware-jobs',params=target)
            self.assertEqual(result.status_code,200,result.text)
            report=result.json();self.assertEqual(report['jobs'][0]['id'],job['id'])
            self.assertTrue(report['native_busy']);self.assertFalse(report['execution_available'])
            self.assertNotIn(claim['lease'],result.text);self.assertNotIn('lease_sha256',result.text)
            self.assertEqual(browser.get('/api/firmware-jobs',params={'expected_mower_id':'other'}).status_code,400)
            self.assertIn(browser.post('/api/firmware-jobs',json=target).status_code,(404,405))
        self.assertEqual(self.jobs.get(job['id'])['worker_attempts'],1)

    def test_completion_requires_all_phases_and_independent_full_image_proof(self):
        job,lease=self.running()
        with self.assertRaises(ValueError):self.jobs.finish(job['id'],lease,{'status':'success'})
        for phase in PHASES:
            self.jobs.claim_phase(job['id'],lease,phase);self.jobs.complete_phase(job['id'],lease,phase)
        declared=contract();spec=declared['packages']['diagnostic']
        proof={'job_id':job['id'],'mode':'diagnostic','identity_verified':True,'identity':{'serial_number':SERIAL,'version':declared['version']},
            'status':'SIGNED_WORKER_TARGET_WIRELESSLY_VERIFIED_OWN_STAGE_RETIRED',
            'expected_before_sha256':spec['before_sha256'],'expected_after_sha256':spec['after_sha256'],
            'before_blocks':declared['images']['baseline']['blocks'],'after_blocks':declared['images']['diagnostic']['blocks'],
            'file_readbacks':[{'name':name,**data} for name,data in spec['files'].items()],
            'stage_acknowledged':True,'stage_rpc_result':0,'stage_reply_bytes':0,'restart_frame_transmitted':True,
            'stage_retirement_acknowledged':True,'retirement_rpc_result':0,'retirement_reply_bytes':0,
            'operator_pin_requests_sent':0,'final_login_level':'00','startup_accepted':True,
            'startup_classification':{'kind':'SINGLE_MAIN_START'},'stable_version_checks':12}
        invalid=deepcopy(proof);invalid['after_blocks'].pop()
        with self.assertRaises(ValueError):self.jobs.finish(job['id'],lease,invalid)
        self.assertTrue(self.jobs.busy())
        unknown=deepcopy(proof);unknown['startup_classification']['kind']='UNEXPLAINED_STARTUP_SEQUENCE'
        with self.assertRaises(ValueError):self.jobs.finish(job['id'],lease,unknown)
        result=self.jobs.finish(job['id'],lease,proof)
        self.assertEqual(result['status'],'verified');self.assertFalse(self.jobs.busy())
        self.assertEqual(result['verified_image_sha256'],spec['after_sha256'])
