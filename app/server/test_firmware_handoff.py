"""PC-only explicit handoff, selected mower binding and duplicate submission."""
from datetime import timedelta
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock,patch
from uuid import uuid4

from fastapi.testclient import TestClient
from .firmware_launcher import FirmwareLauncher
from .main import create_app
from .service import CompanionService
from .store import Store
from .test_firmware_jobs import NOW
from .test_firmware_preflight import capture
from .test_map_locations import MID,snapshot
from .test_map_location_service import Client

ROOT=Path(__file__).resolve().parents[2]


class HandoffTests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory(dir=ROOT/'app/private/test-workspaces');self.addCleanup(temp.cleanup)
        self.root=Path(temp.name);self.store=Store(self.root/'observations.sqlite3')
        self.launcher=Mock();self.launcher.configured.return_value=True;self.launcher.launch.return_value=12345
        self.service=CompanionService(self.store,client_factory=Client,firmware_launcher=self.launcher)
        self.addCleanup(self.service.close)
        self.service.connect('key','secret')
        self.service.firmware_preflight.accept(snapshot(),capture(NOW))
        self.clock=patch('app.server.firmware_jobs.utc',return_value=NOW+timedelta(seconds=10));self.clock.start();self.addCleanup(self.clock.stop)
        self.view=patch.object(self.service.firmware_preflight,'view',wraps=lambda s:self.service.firmware_preflight.__class__.view(
            self.service.firmware_preflight,s,now=NOW+timedelta(seconds=10)));self.view.start();self.addCleanup(self.view.stop)
        self.browser=TestClient(create_app(self.service))

    def review(self,mode='diagnostic'):
        target={'request_id':str(uuid4()),'expected_mower_id':MID,'mode':mode}
        response=self.browser.post('/api/firmware-jobs/review',json=target)
        self.assertEqual(response.status_code,200,response.text)
        job=next(row for row in response.json()['jobs'] if row['id']==target['request_id'])
        return job

    def target(self,job):
        return {'expected_mower_id':MID,'job_id':job['id'],'expected_revision':job['revision'],
                'safe_space':True,'pico_detached':True,'keep_stopped':True}

    def test_review_is_passive_and_repeated_start_launches_once(self):
        job=self.review();self.launcher.launch.assert_not_called()
        target=self.target(job)
        for _ in range(2):
            result=self.browser.post('/api/firmware-jobs/start',json=target)
            self.assertEqual(result.status_code,202,result.text)
            self.assertEqual(result.json()['jobs'][0]['status'],'reserved')
            self.assertNotIn('lease',result.text)
        self.launcher.launch.assert_called_once()

    def test_wrong_mower_bad_setup_wrong_image_and_pending_native_read_cannot_launch(self):
        job=self.review();target=self.target(job)
        for change in ({'expected_mower_id':'other'},{'safe_space':False},{'keep_stopped':False},
                       {'pico_detached':False},{'expected_revision':True},{'mode':'arbitrary'}):
            result=self.browser.post('/api/firmware-jobs/start',json={**target,**change})
            self.assertIn(result.status_code,(400,422),result.text)
        with self.service.location_bridge.lock:
            result=self.browser.post('/api/firmware-jobs/start',json=target)
            self.assertIn(result.status_code,(400,502),result.text)
        result=self.browser.post('/api/firmware-jobs/review',json={'request_id':str(uuid4()),'expected_mower_id':MID,'mode':'restore'})
        self.assertEqual(result.status_code,400,result.text)
        self.launcher.launch.assert_not_called()

    def test_failed_handoff_preserves_reserved_job_and_only_explicit_unstarted_cancel_releases_it(self):
        job=self.review();self.launcher.launch.side_effect=OSError('Simulated handoff interruption')
        result=self.browser.post('/api/firmware-jobs/start',json=self.target(job))
        self.assertEqual(result.status_code,202,result.text)
        self.assertEqual(result.json()['jobs'][0]['status'],'reserved')
        self.assertTrue(result.json()['handoff_uncertain'])
        current=self.service.firmware_jobs.get(job['id'])
        cancelled=self.browser.post('/api/firmware-jobs/cancel-unstarted',json={'expected_mower_id':MID,
            'job_id':job['id'],'expected_revision':current['revision']})
        self.assertEqual(cancelled.status_code,200,cancelled.text)
        self.assertEqual(cancelled.json()['jobs'][0]['status'],'not_activated')
        self.assertFalse(self.service.firmware_jobs.busy())

    def test_start_does_not_hold_cloud_io_lock(self):
        job=self.review()
        def launch(*_):
            from concurrent.futures import ThreadPoolExecutor
            def other_thread():
                acquired=self.service.io_lock.acquire(blocking=False)
                if acquired:self.service.io_lock.release()
                return acquired
            with ThreadPoolExecutor(max_workers=1) as executor:self.assertTrue(executor.submit(other_thread).result(timeout=2))
        self.launcher.launch.side_effect=launch
        self.assertEqual(self.browser.post('/api/firmware-jobs/start',json=self.target(job)).status_code,202)

    def test_real_handoff_uses_stdin_and_fresh_directory_without_wait_or_lease_disclosure(self):
        root=self.root/'fake-app';private=root/'app/private';private.mkdir(parents=True)
        store=Store(private/'observations.sqlite3');launcher=FirmwareLauncher(store,root)
        launcher.script.parent.mkdir(parents=True);launcher.script.write_text('# fixture worker\n')
        record=self.review();record['status']='reserved';secret='x'*43
        process=Mock(pid=12345,stdin=io.BytesIO())
        payload=[]
        original_close=process.stdin.close
        process.stdin.close=lambda:payload.append(process.stdin.getvalue())
        with patch('app.server.firmware_launcher.subprocess.Popen',return_value=process) as spawn:
            self.assertEqual(launcher.launch(record,secret),12345)
            self.assertNotIn(secret,str(spawn.call_args));self.assertEqual(json.loads(payload[0]),{'lease':secret})
            with self.assertRaises(FileExistsError):launcher.launch(record,secret)
            self.assertEqual(spawn.call_count,1)
        original_close()
        self.assertNotIn(secret,(private/'firmware-job-processes'/record['id']/'handoff.json').read_text())
        process.wait.assert_not_called();process.kill.assert_not_called()
