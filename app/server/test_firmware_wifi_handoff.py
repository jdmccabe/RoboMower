"""Explicit PC delivery requests, private PIN handoff and shared ownership."""
import io
import json
from pathlib import Path
import unittest
from unittest.mock import Mock,patch
from uuid import uuid4

from .firmware_launcher import FirmwareLauncher
from .store import Store
from .test_firmware_delivery import NETWORK
from . import test_firmware_handoff as handoff
from .test_map_locations import MID


class WifiHandoffTests(unittest.TestCase):
    setUp=handoff.HandoffTests.setUp
    target=handoff.HandoffTests.target

    def review(self):
        target={'expected_mower_id':MID,'request_id':str(uuid4()),'mode':'restore','network':NETWORK}
        response=self.browser.post('/api/firmware-jobs/review-wifi',json=target)
        self.assertEqual(response.status_code,200,response.text)
        return next(row for row in response.json()['jobs'] if row['id']==target['request_id'])

    def test_wifi_review_and_start_are_explicit_deduplicated_and_have_no_install_authority(self):
        job=self.review();self.assertEqual(job['operation'],'wifi_delivery')
        self.launcher.launch.assert_not_called();self.launcher.launch_wifi.assert_not_called()
        self.assertEqual(self.browser.post('/api/firmware-jobs/start',json=self.target(job)).status_code,400)
        for _ in range(2):
            response=self.browser.post('/api/firmware-jobs/start-wifi',json={**self.target(job),'pin':'0427','remember_pin':True})
            self.assertEqual(response.status_code,202,response.text)
            self.assertNotIn('0427',response.text);self.assertNotIn('lease',response.text)
        self.assertEqual(self.launcher.launch_wifi.call_count,1);self.launcher.launch.assert_not_called()
        self.assertEqual(self.launcher.launch_wifi.call_args.args[2:],('0427',True))
        self.assertTrue(self.service.firmware_jobs.busy())

    def test_saved_pin_is_loaded_only_on_the_explicit_pc_start(self):
        vault=self.service.owner_pin_vault;vault.load=Mock(return_value='7319')
        job=self.review();vault.load.assert_not_called()
        response=self.browser.post('/api/firmware-jobs/start-wifi',json=self.target(job))
        self.assertEqual(response.status_code,202,response.text);vault.load.assert_called_once()
        self.assertNotIn('7319',response.text);self.assertEqual(self.launcher.launch_wifi.call_args.args[2],'7319')

    def test_saved_history_exposes_filtered_failure_details_without_launch_or_release(self):
        from .test_transfer_diagnostics import report
        job=self.review();jobs=self.service.firmware_jobs
        claim=jobs.reserve(job['id'],job['revision'],safe_space=True,pico_detached=True,keep_stopped=True)
        jobs.bind_worker(job['id'],claim['lease'],1234,protocol='fixed-wifi-delivery-phases-v1')
        for phase in ('preflight','listener','redirect'):
            jobs.claim_phase(job['id'],claim['lease'],phase);jobs.complete_phase(job['id'],claim['lease'],phase)
        jobs.claim_phase(job['id'],claim['lease'],'transfer')
        jobs.fail(job['id'],claim['lease'],'connection_lost',transfer_report=report())
        response=self.browser.get('/api/firmware-jobs',params={'expected_mower_id':MID})
        self.assertEqual(response.status_code,200,response.text)
        saved=next(row for row in response.json()['jobs'] if row['id']==job['id'])
        self.assertEqual(saved['transfer_diagnostics']['last_write']['returned_length'],1799)
        self.assertEqual(saved['status'],'uncertain');self.assertTrue(jobs.busy())
        self.assertFalse(saved['can_close_before_activation'])
        self.assertNotIn(json.dumps('0427'),response.text);self.assertNotIn('private key',response.text)
        self.assertNotIn(claim['lease'],response.text)
        self.launcher.launch.assert_not_called();self.launcher.launch_wifi.assert_not_called()

    def test_invalid_pin_addresses_and_unconfirmed_setup_launch_nothing(self):
        job=self.review()
        self.assertEqual(self.browser.post('/api/firmware-jobs/start-wifi',json={**self.target(job),'pin':'abc'}).status_code,400)
        self.assertEqual(self.browser.post('/api/firmware-jobs/start-wifi',json={**self.target(job),'safe_space':False}).status_code,400)
        self.assertEqual(self.browser.post('/api/firmware-jobs/review-wifi',json={'expected_mower_id':MID,'request_id':str(uuid4()),
            'mode':'restore','network':{**NETWORK,'client_ip':'8.8.8.8'}}).status_code,400)
        self.launcher.launch_wifi.assert_not_called();self.assertFalse(self.service.firmware_jobs.busy())

    def test_pin_and_lease_cross_stdin_only_with_no_child_wait_or_secret_disk_file(self):
        root=self.root/'fake-app';private=root/'app/private';private.mkdir(parents=True)
        launcher=FirmwareLauncher(Store(private/'observations.sqlite3'),root)
        script=launcher.script.parent/'app_wifi_delivery_worker.py';script.parent.mkdir(parents=True);script.write_text('# fixture\n')
        job=self.review();job['status']='reserved';lease='l'*43;secret='0427'
        process=Mock(pid=12345,stdin=io.BytesIO());payload=[];original_close=process.stdin.close
        process.stdin.close=lambda:payload.append(process.stdin.getvalue())
        with patch('app.server.firmware_launcher.subprocess.Popen',return_value=process) as spawn:
            launcher.launch_wifi(job,lease,secret,True)
            self.assertNotIn(secret,str(spawn.call_args));self.assertNotIn(lease,str(spawn.call_args))
            self.assertEqual(json.loads(payload[0]),{'lease':lease,'pin':secret,'remember_pin':True})
            with self.assertRaises(FileExistsError):launcher.launch_wifi(job,lease,secret,True)
            self.assertEqual(spawn.call_count,1)
        original_close();process.wait.assert_not_called();process.kill.assert_not_called()
        for path in (private/'firmware-job-processes'/job['id']).iterdir():
            self.assertNotIn(secret,path.read_text());self.assertNotIn(lease,path.read_text())
