"""Cloud command contracts; no owner account or mower traffic."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient

from .commands import command_plan, verification
from .service import CompanionService, ApiError, normalize
from .store import Store
from .main import create_app
from .test_service import FakeClient, RESOURCE


def park_report(seconds, activity='NOT_APPLICABLE', state='IN_OPERATION', *, lag=0):
    receipt = datetime(2026, 11, 7, tzinfo=timezone.utc) + timedelta(seconds=seconds)
    return {'observed_at': receipt.isoformat(), 'source_timestamp': int(receipt.timestamp() * 1000 - lag * 1000),
            'connected': True, 'status': {'state':state, 'activity':activity, 'error_code':0}}


class ParkVerificationTests(unittest.TestCase):
    def setUp(self):
        self.before = park_report(50, state='STOPPED', lag=49)

    def check(self, report, previous=None):
        return verification('ParkUntilNextSchedule', {}, report, self.before, previous)

    def test_travel_is_progress_and_charger_activity_is_arrival(self):
        for activity, phase, matches in [('GOING_HOME','travelling',None), ('CHARGING','charging',True),
                                         ('PARKED_IN_CS','docked',True)]:
            with self.subTest(activity=activity):
                result = self.check(park_report(54, activity))
                self.assertIs(result['matches'], matches)
                self.assertEqual(result['park']['phase'], phase)

    def test_stale_or_disconnected_dock_reports_preserve_fresh_travel(self):
        travel = self.check(park_report(54, 'GOING_HOME'))
        previous = travel['park']['last_evidence']
        for report, phase in [
            (park_report(55, 'PARKED_IN_CS', lag=1),'stale'),
            (park_report(55, 'PARKED_IN_CS', lag=6),'stale'),
            (park_report(55, 'PARKED_IN_CS', lag=-5),'stale'),
            (park_report(240, 'PARKED_IN_CS', lag=182),'stale'),
            ({**park_report(55, 'PARKED_IN_CS'), 'connected':False},'offline'),
            ({**park_report(55, 'PARKED_IN_CS'), 'source_timestamp':None},'unknown'),
        ]:
            with self.subTest(report=report):
                result = self.check(report, travel)
                self.assertIsNone(result['matches'])
                self.assertEqual(result['park'], {'phase':phase, 'last_evidence':previous})

    def test_stopped_or_fault_takes_precedence_over_travel(self):
        stopped = self.check(park_report(54, 'GOING_HOME', 'STOPPED'))
        fault = self.check(park_report(55, 'GOING_HOME', 'ERROR'))
        self.assertEqual((stopped['park']['phase'], stopped['matches']), ('stopped', False))
        self.assertEqual((fault['park']['phase'], fault['matches']), ('fault', False))


class CommandClient(FakeClient):
    def __init__(self, *args):
        super().__init__(*args)
        self.resource = deepcopy(RESOURCE)
        self.resource['data']['attributes'].update(
            capabilities={'workAreas': True, 'canConfirmError': True},
            workAreas=[{'workAreaId': 7, 'name': 'Fixture area'}])
        self.fail_write = False

    def mower(self, mid):
        self.calls.append(('read', mid))
        if self.fail: raise ApiError('Synthetic read failure')
        return deepcopy(self.resource)

    def request(self, method, path, payload=None):
        self.calls.append((method, path, payload))
        if self.fail_write: raise ApiError('Synthetic uncertain transport failure')
        self.resource['data']['attributes']['mower'].update(state='PAUSED')
        self.resource['data']['attributes']['metadata']['statusTimestamp'] += 1
        return 202, {'data': {'id': 'synthetic-command'}}


class CommandTests(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).resolve().parents[1] / 'private/test-workspaces'
        root.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=root)
        self.addCleanup(self.temp.cleanup)
        self.service = CompanionService(Store(Path(self.temp.name)/'observations.sqlite3'), CommandClient)
        self.addCleanup(self.service.close)
        self.service.connect('synthetic-key', 'synthetic-secret')

    def test_timed_and_area_start_have_exact_vendor_payloads(self):
        snapshot = normalize(self.service.client.resource)
        plan = command_plan('Start', {'minutes':30}, snapshot)
        self.assertEqual(plan['body'], {'data':{'type':'Start','attributes':{'duration':30}}})
        area = command_plan('StartInWorkArea', {'minutes':60,'area_id':7}, snapshot)
        self.assertEqual(area['body']['data']['attributes'], {'duration':60,'workAreaId':7})
        for bad in ({'minutes':0}, {'minutes':True}, {'minutes':65001}, {'minutes':30,'url':'https://example.test'}):
            with self.assertRaises(ValueError): command_plan('Start', bad, snapshot)
        with self.assertRaises(ValueError): command_plan('StartInWorkArea', {'minutes':60,'area_id':8}, snapshot)
        with self.assertRaises(ValueError): command_plan('ResetFirmware', {}, snapshot)

    def test_confirm_error_rechecks_both_capability_and_current_confirmability(self):
        snapshot = normalize(self.service.client.resource)
        with self.assertRaises(ValueError): command_plan('ConfirmError', {'error_code':25}, snapshot)
        snapshot['status'].update(error_code=25, error_confirmable=True)
        self.assertTrue(command_plan('ConfirmError', {'error_code':25}, snapshot)['path'].endswith('/errors/confirm'))
        with self.assertRaises(ValueError): command_plan('ConfirmError', {'error_code':26}, snapshot)
        snapshot['capabilities']['canConfirmError'] = False
        with self.assertRaises(ValueError): command_plan('ConfirmError', {'error_code':25}, snapshot)

    def test_one_request_id_sends_once_and_survives_service_reopen(self):
        nonce = 'c3525a1d-c1aa-4c44-9eec-7f8c10000001'
        self.service.command(nonce, 'Pause', {})
        first = self.service.view()['commands'][0]
        self.assertEqual(first['status'], 'accepted')
        self.assertTrue(first['verification']['matches'])
        self.service.command(nonce, 'Pause', {})
        writes = [c for c in self.service.client.calls if isinstance(c, tuple) and c[0]=='POST']
        self.assertEqual(len(writes), 1)
        reopened = CompanionService(self.service.store, CommandClient)
        self.addCleanup(reopened.close)
        reopened.connect('synthetic-key', 'synthetic-secret')
        reopened.command(nonce, 'Pause', {})
        self.assertFalse(any(c[0]=='POST' for c in reopened.client.calls if isinstance(c, tuple)))
        with self.assertRaises(ValueError): self.service.command(nonce, 'ParkUntilFurtherNotice', {})

    def test_uncertain_submission_is_not_retried_or_called_success(self):
        self.service.client.fail_write = True
        nonce = 'c3525a1d-c1aa-4c44-9eec-7f8c10000002'
        self.service.command(nonce, 'Pause', {})
        result = self.service.view()['commands'][0]
        self.assertEqual(result['status'], 'uncertain')
        self.assertIsNone(result.get('verification'))
        self.service.command(nonce, 'Pause', {})
        self.assertEqual(sum(c[0]=='POST' for c in self.service.client.calls if isinstance(c,tuple)), 1)

    def test_existing_refresh_records_park_return_to_stopped_without_resending(self):
        nonce = 'c3525a1d-c1aa-4c44-9eec-7f8c10000010'
        client = self.service.client
        attrs = client.resource['data']['attributes']
        write = client.request
        with patch('app.server.service.utc_now') as clock:
            def report(seconds, activity='NOT_APPLICABLE', state='IN_OPERATION', lag=0):
                sample = park_report(seconds, activity, state, lag=lag)
                clock.return_value = sample['observed_at']
                attrs['metadata'].update(connected=True, statusTimestamp=sample['source_timestamp'])
                attrs['mower'].update(activity=activity, state=state)

            def submit(method, path, payload):
                reply = write(method, path, payload)
                report(52, lag=-0.4)
                attrs['planner'] = {'override':{'action':'FORCE_PARK'}}
                return reply

            report(50, state='STOPPED', lag=49)
            with patch.object(client, 'request', side_effect=submit):
                first = self.service.command(nonce, 'ParkUntilNextSchedule', {})['commands'][0]
            report(81, state='STOPPED', lag=17)
            calls = len(client.calls)
            stopped = self.service.refresh()['commands'][0]
            self.assertEqual(client.calls[calls:], [('read', 'real-mower')])
            self.assertEqual(first['status'], 'accepted')
            self.assertEqual(first['verification']['park']['phase'], 'park_requested')
            self.assertEqual(stopped['verification']['park']['phase'], 'stopped')
            self.assertIs(stopped['verification']['matches'], False)

            report(240, 'PARKED_IN_CS')
            later = self.service.refresh()['commands'][0]
            self.assertEqual(later['verification'], stopped['verification'])
            checked = self.service.verify_command(nonce)['commands'][0]
            self.assertEqual(checked['verification']['park']['phase'], 'docked')
        self.assertEqual(sum(c[0]=='POST' for c in client.calls if isinstance(c,tuple)), 1)

    def test_failed_preflight_and_demo_send_no_command(self):
        self.service.client.fail = True
        self.service.command('c3525a1d-c1aa-4c44-9eec-7f8c10000003', 'Pause', {})
        self.assertEqual(self.service.view()['commands'][0]['status'], 'not_sent')
        self.assertFalse(any(c[0]=='POST' for c in self.service.client.calls if isinstance(c,tuple)))
        self.service.demo()
        with self.assertRaises(ValueError): self.service.command('c3525a1d-c1aa-4c44-9eec-7f8c10000004', 'Pause', {})

    def test_wrong_mower_response_and_changed_confirmable_fault_send_nothing(self):
        self.service.client.resource['data']['id'] = 'unexpected-mower'
        self.service.command('c3525a1d-c1aa-4c44-9eec-7f8c10000005', 'Pause', {})
        self.assertEqual(self.service.view()['commands'][0]['status'], 'not_sent')
        self.service.client.resource['data']['id'] = 'real-mower'
        self.service.client.resource['data']['attributes']['mower'].update(errorCode=26,isErrorConfirmable=True)
        self.service.command('c3525a1d-c1aa-4c44-9eec-7f8c10000006', 'ConfirmError', {'error_code':25})
        self.assertEqual(self.service.view()['commands'][0]['status'], 'not_sent')
        self.assertFalse(any(c[0]=='POST' for c in self.service.client.calls if isinstance(c,tuple)))

    def test_fixed_http_command_surface_rejects_extra_target_and_unknown_action(self):
        with TestClient(create_app(self.service)) as client:
            payload = {'request_id':'c3525a1d-c1aa-4c44-9eec-7f8c10000007','expected_mower_id':'real-mower','kind':'Pause','params':{}}
            self.assertEqual(client.post('/api/commands',json={**payload,'url':'https://example.test'}).status_code,422)
            self.assertEqual(client.post('/api/commands',json={**payload,'kind':'SetPin'}).status_code,400)
            self.assertEqual(client.post('/api/commands',json=payload,headers={'Origin':'https://example.test'}).status_code,403)
            result = client.post('/api/commands',json=payload)
            self.assertEqual(result.status_code,200)
            self.assertEqual(result.json()['commands'][0]['status'],'accepted')
            self.assertNotIn('before',result.json()['commands'][0])
            wrong={**payload,'request_id':'c3525a1d-c1aa-4c44-9eec-7f8c10000009','expected_mower_id':'other-mower'}
            self.assertEqual(client.post('/api/commands',json=wrong).status_code,400)

    def test_interrupted_request_is_not_replayed_after_startup(self):
        nonce='c3525a1d-c1aa-4c44-9eec-7f8c10000008'
        self.service.store.claim_command({'id':nonce,'kind':'Pause','params':{},'mower_id':'real-mower',
                                          'created_at':'2026-11-03T00:00:00Z','status':'submitting','verification':None})
        self.service.store.mark_interrupted_commands()
        self.service.command(nonce,'Pause',{})
        self.assertEqual(self.service.view()['commands'][0]['status'],'uncertain')
        self.assertFalse(any(c[0]=='POST' for c in self.service.client.calls if isinstance(c,tuple)))


if __name__ == '__main__': unittest.main()
