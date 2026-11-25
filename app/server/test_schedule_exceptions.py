"""Temporary schedule exceptions against a synthetic account and isolated SQLite."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from .commands import command_plan
from .main import create_app
from .service import ApiError, CompanionService
from .store import Store
from .test_commands import CommandClient


BASE = datetime(2026, 11, 10, 20, 0, tzinfo=timezone.utc)
REQUEST = 'f2403dd9-6109-49d9-8406-5bf0b7228f00'
NEXT = 'f2403dd9-6109-49d9-8406-5bf0b7228f01'
PARAMS = {'reason':'event', 'resume_policy':'timed', 'end_at':'2026-11-10T21:00:00.000Z', 'expected_exception_id':None}


def planner(action='NOT_ACTIVE', restriction='NONE'):
    return {'override':{'action':action}, 'restrictedReason':restriction}


def report(second=0, mode='MAIN_AREA', *, age=0, connected=True, plan=None):
    now = BASE+timedelta(seconds=second)
    return {'source':'cloud', 'mower':{'id':'real-mower'}, 'observed_at':now.isoformat(),
            'source_timestamp':int(now.timestamp()*1000)-age*1000, 'connected':connected,
            'status':{'mode':mode,'state':'IN_OPERATION','activity':'MOWING','error_code':0},
            'planner':planner() if plan is None else plan}


class ScheduleExceptionPlanTests(unittest.TestCase):
    def test_timed_and_manual_send_only_documented_park_actions(self):
        timed = command_plan('ScheduleException', PARAMS, report(second=1))
        self.assertEqual(timed['path'], '/mowers/real-mower/actions')
        self.assertEqual(timed['body'], {'data':{'type':'Park','attributes':{'duration':60}}})
        manual = command_plan('ScheduleException', {**PARAMS,'resume_policy':'manual','reason':'maintenance'}, report())
        self.assertEqual(manual['body'], {'data':{'type':'ParkUntilFurtherNotice'}})

    def test_rejects_elapsed_deadlines_bad_fields_and_conflicting_or_stale_reports(self):
        for changed in (
            {'end_at':'2026-11-10T19:59:00.000Z'},
            {'end_at':'2026-11-10T20:00:00.000Z'},
            {'end_at':'2026-11-10T21:00:00'},
            {'end_at':'2027-01-01T00:00:00.000Z'},
            {'reason':'unexpected free text'}, {'resume_policy':'start_now'}, {'expected_exception_id':'wrong'},
            {'url':'https://example.test'},
        ):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                command_plan('ScheduleException', {**PARAMS,**changed}, report())
        for snapshot in (
            report(connected=False), report(age=181), report(age=-2), report(mode='HOME'),
            report(mode='SECONDARY_AREA'), report(plan={}), report(plan=planner('FORCE_PARK','PARK_OVERRIDE')),
            report(plan=planner(restriction='EXTERNAL')), report(plan=planner(restriction='FOTA')),
        ):
            with self.subTest(snapshot=snapshot), self.assertRaises(ValueError):
                command_plan('ScheduleException', PARAMS, snapshot)


class ExceptionClient(CommandClient):
    def request(self, method, path, payload=None):
        self.calls.append((method,path,payload))
        if self.fail_write: raise ApiError('Synthetic uncertain transport failure')
        return 202, {}


class ScheduleExceptionServiceTests(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).resolve().parents[1]/'private/test-workspaces'
        root.mkdir(parents=True, exist_ok=True)
        temp = TemporaryDirectory(dir=root)
        self.addCleanup(temp.cleanup)
        self.service = CompanionService(Store(Path(temp.name)/'fixture.sqlite3'), ExceptionClient)
        self.addCleanup(self.service.close)
        self.service.connect('synthetic-key','synthetic-secret')
        self.clock = self.enterContext(patch('app.server.service.utc_now'))
        self.set_report(0)

    def set_report(self, second, mode='MAIN_AREA', *, age=0, connected=True, plan=None):
        s = report(second, mode, age=age, connected=connected, plan=plan)
        self.clock.return_value = s['observed_at']
        attrs = self.service.client.resource['data']['attributes']
        attrs['metadata'].update(statusTimestamp=s['source_timestamp'], connected=connected)
        attrs['mower'].update(mode=mode, activity='MOWING' if mode=='MAIN_AREA' else 'PARKED_IN_CS')
        attrs['planner'] = s['planner']

    def writes(self):
        return [c for c in self.service.client.calls if isinstance(c,tuple) and c[0]=='POST']

    def test_review_scope_exact_send_timer_and_reported_expiry(self):
        request = {'request_id':REQUEST,'expected_mower_id':'real-mower','kind':'ScheduleException','params':PARAMS}
        self.service.vault.forget()
        with TestClient(create_app(self.service)) as app:
            wrong = app.post('/api/commands',json={**request,'expected_mower_id':'other'})
            self.assertEqual(wrong.status_code,400)
            before = app.get('/api/workspace').json()
            self.assertIsNone(before['schedule_exception'])
            result = app.post('/api/commands',json=request)
            self.assertEqual(result.status_code,200)
            exception = result.json()['schedule_exception']
            self.assertEqual(exception['request']['status'],'accepted')
            self.assertEqual(exception['estimated_end_at'],'2026-11-10T21:00:00+00:00')
            self.assertEqual(exception['report'],'awaiting')
            self.assertNotIn('before',exception['request'])
            self.assertEqual(self.writes()[0][2], {'data':{'type':'Park','attributes':{'duration':60}}})
            self.assertEqual(app.post('/api/commands',json=request).status_code,200)
            self.assertEqual(app.post('/api/commands',json={**request,'request_id':NEXT}).status_code,400)

            self.set_report(10,plan=planner('FORCE_PARK','PARK_OVERRIDE'))
            active = app.post('/api/commands/'+REQUEST+'/verify').json()['schedule_exception']
            self.assertEqual(active['report'],'timed_hold')
            self.clock.return_value = (BASE+timedelta(seconds=3660)).isoformat()
            elapsed = app.get('/api/workspace').json()['schedule_exception']
            self.assertTrue(elapsed['end_passed'])
            self.assertEqual(elapsed['report'],'awaiting')
            self.set_report(3660)
            ended = app.post('/api/refresh',json={}).json()['schedule_exception']
            self.assertEqual(ended['report'],'schedule')
            self.assertTrue(ended['end_passed'])
            self.assertEqual(len(self.writes()),1)

    def test_manual_review_time_does_not_resume_and_request_survives_restart(self):
        params = {**PARAMS,'resume_policy':'manual','reason':'maintenance'}
        self.service.command(REQUEST,'ScheduleException',params)
        self.set_report(3660,mode='HOME')
        value = self.service.refresh()['schedule_exception']
        self.assertEqual(value['report'],'manual_hold')
        self.assertIsNone(value['estimated_end_at'])
        self.assertTrue(value['end_passed'])
        self.assertEqual(len(self.writes()),1)
        self.assertEqual(self.writes()[0][2], {'data':{'type':'ParkUntilFurtherNotice'}})

        for index in range(22):
            self.service.store.claim_command({
                'id':f'fixture-history-{index}','kind':'Pause','params':{},'mower_id':'real-mower',
                'status':'rejected','created_at':self.clock.return_value,
            })
        reopened = CompanionService(self.service.store, ExceptionClient)
        self.addCleanup(reopened.close)
        reopened.connect('synthetic-key','synthetic-secret')
        value = reopened.view()
        self.assertFalse(any(c['id']==REQUEST for c in value['commands']))
        self.assertEqual(value['schedule_exception']['request']['id'],REQUEST)
        reopened.command(REQUEST,'ScheduleException',params)
        self.assertFalse(any(c[0]=='POST' for c in reopened.client.calls if isinstance(c,tuple)))
        reopened.demo()
        self.assertIsNone(reopened.view()['schedule_exception'])

    def test_uncertain_exception_is_retained_and_stale_preflight_sends_nothing(self):
        self.service.client.fail_write = True
        value = self.service.command(REQUEST,'ScheduleException',PARAMS)
        self.assertEqual(value['schedule_exception']['request']['status'],'uncertain')
        self.assertIsNone(value['schedule_exception']['estimated_end_at'])
        self.service.client.fail_write = False
        blocked = self.service.command(NEXT,'ScheduleException',{**PARAMS,'expected_exception_id':REQUEST})
        self.assertEqual(blocked['commands'][0]['status'],'not_sent')
        self.assertEqual(blocked['schedule_exception']['request']['id'],REQUEST)
        self.assertEqual(len(self.writes()),1)

    def test_two_reviews_of_the_same_previous_exception_cannot_both_claim(self):
        ready = Barrier(2)

        def claim(nonce):
            ready.wait(timeout=5)
            try:
                claimed, _ = self.service.store.claim_command({
                    'id':nonce,'kind':'ScheduleException','params':PARAMS,'mower_id':'real-mower',
                    'created_at':BASE.isoformat(),'status':'preparing',
                })
                return claimed
            except ValueError as error:
                self.assertIn('latest exception changed',str(error))
                return False

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(claim,(REQUEST,NEXT))),[False,True])
        self.assertEqual(len(self.service.store.commands('real-mower')),1)
