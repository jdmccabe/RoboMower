"""Future parking events through an isolated service and fake cloud account."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier, Event
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from .main import create_app
from .service import CompanionService
from .store import Store
from .test_schedule_exceptions import BASE, ExceptionClient, planner


FIRST = 'f894cadb-7440-4c9f-97b1-24933cbbdd00'
SECOND = 'f894cadb-7440-4c9f-97b1-24933cbbdd01'
THIRD = 'f894cadb-7440-4c9f-97b1-24933cbbdd02'


def window(start, end, *, policy='timed', missed='skip'):
    def utc_minute(minute):
        return (BASE+timedelta(minutes=minute)).isoformat(timespec='milliseconds').replace('+00:00','Z')
    return {'start_at':utc_minute(start), 'end_at':utc_minute(end), 'reason':'event',
            'resume_policy':policy, 'missed_start':missed}


class EventClient(ExceptionClient):
    def __init__(self,*args):
        super().__init__(*args)
        other = deepcopy(self.resource)
        other['data']['id'] = 'other-mower'
        self.resources = {'real-mower':self.resource, 'other-mower':other}

    def mowers(self):
        return {'data':[value['data'] for value in self.resources.values()]}

    def mower(self,mid):
        self.calls.append(('read',mid))
        return deepcopy(self.resources[mid])


class ScheduleEventTests(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).resolve().parents[1]/'private/test-workspaces'
        root.mkdir(parents=True,exist_ok=True)
        temp = TemporaryDirectory(dir=root)
        self.addCleanup(temp.cleanup)
        self.service = CompanionService(Store(Path(temp.name)/'events.sqlite3'),EventClient)
        self.addCleanup(self.service.close)
        self.clock = self.enterContext(patch('app.server.service.utc_now'))
        self.clock.return_value = BASE.isoformat()
        self.service.connect('fixture-key','fixture-secret')
        self.at(0)

    def at(self, second, *, mode='MAIN_AREA'):
        now = BASE+timedelta(seconds=second)
        self.clock.return_value = now.isoformat()
        for resource in self.service.client.resources.values():
            attrs = resource['data']['attributes']
            attrs['metadata'].update(connected=True,statusTimestamp=int(now.timestamp()*1000))
            attrs['mower'].update(mode=mode,state='IN_OPERATION',activity='MOWING')
            attrs['planner'] = planner()
        return now

    def add(self, event_id, values, mid='real-mower'):
        return self.service.create_schedule_event(event_id,mid,values)

    def entries(self):
        return {event['id']:event for event in self.service.schedule_event_list()['events']}

    def writes(self):
        return [call for call in self.service.client.calls if call[0]=='POST']

    def test_waits_until_due_and_uses_the_reviewed_mower_even_when_selection_changes(self):
        self.add(FIRST,window(60,90))
        self.service.refresh('other-mower')
        self.at(3599)
        before = list(self.service.client.calls)
        self.service.run_due_schedule_event()
        self.assertEqual(self.service.client.calls,before)
        self.at(3600)
        self.service.run_due_schedule_event()
        self.service.run_due_schedule_event()
        self.assertEqual(self.service.view()['snapshot']['mower']['id'],'other-mower')
        self.assertEqual(self.writes(),[('POST','/mowers/real-mower/actions',{'data':{'type':'Park','attributes':{'duration':30}}})])
        self.assertEqual(self.entries(),{})
        self.service.refresh('real-mower')
        event = self.entries()[FIRST]
        self.assertEqual(event['state'],'claimed')
        self.assertEqual(event['command']['status'],'accepted')
        self.assertEqual(self.service.view()['schedule_exception']['request']['scheduled_event_id'],FIRST)

    def test_late_and_expired_events_follow_the_reviewed_missed_start_policy(self):
        self.add(FIRST,window(60,90))
        self.add(SECOND,window(120,150,missed='while_open'))
        self.add(THIRD,window(180,210,policy='manual',missed='while_open'))
        self.at(3661)
        self.service.run_due_schedule_event()
        self.assertEqual(self.entries()[FIRST]['state'],'skipped')
        self.assertEqual(self.writes(),[])
        self.at(7320)
        self.service.run_due_schedule_event()
        self.assertEqual(self.writes()[0][2],{'data':{'type':'Park','attributes':{'duration':28}}})
        self.at(12600)
        self.service.run_due_schedule_event()
        self.assertEqual(self.entries()[THIRD]['state'],'skipped')
        self.assertEqual(len(self.writes()),1)

    def test_manual_policy_conflict_and_review_time_never_send_resume(self):
        self.add(FIRST,window(60,90,policy='manual'))
        self.add(SECOND,window(120,150,policy='manual'))
        self.at(3600)
        self.service.run_due_schedule_event()
        self.assertEqual(self.writes()[0][2],{'data':{'type':'ParkUntilFurtherNotice'}})
        self.at(7200,mode='HOME')
        self.service.run_due_schedule_event()
        self.assertEqual(self.entries()[SECOND]['command']['status'],'not_sent')
        self.assertEqual(len(self.writes()),1)

    def test_preflight_that_finishes_after_the_end_does_not_send(self):
        self.add(FIRST,window(60,61,policy='manual'))
        self.at(3600)
        read = self.service.client.mower

        def late(mid):
            self.at(3660)
            return read(mid)

        with patch.object(self.service.client,'mower',side_effect=late):
            self.service.run_due_schedule_event()
        self.assertEqual(self.entries()[FIRST]['command']['status'],'not_sent')
        self.assertEqual(self.writes(),[])

    def test_restart_preserves_pending_events_and_never_replays_claimed_commands(self):
        self.add(FIRST,window(60,90))
        self.add(SECOND,window(120,150))
        self.add(THIRD,window(180,210))
        _, preparing = self.service.schedule_events.claim_due(['real-mower'],self.at(3600))
        _, submitting = self.service.schedule_events.claim_due(['real-mower'],self.at(7200))
        self.assertNotEqual(preparing['id'],submitting['id'])
        self.service.store.update_command(submitting['id'],status='submitting')

        reopened = CompanionService(self.service.store,EventClient)
        self.addCleanup(reopened.close)
        reopened.connect('fixture-key','fixture-secret')
        reopened.vault.forget()
        reopened.start()
        rows = {event['id']:event for event in reopened.schedule_event_list()['events']}
        self.assertEqual(rows[FIRST]['command']['status'],'not_sent')
        self.assertEqual(rows[SECOND]['command']['status'],'uncertain')
        self.assertEqual(rows[THIRD]['state'],'scheduled')
        reopened.run_due_schedule_event()
        self.assertFalse(any(call[0]=='POST' for call in reopened.client.calls))

    def test_service_loop_dispatches_with_recorder_off(self):
        self.add(FIRST,window(60,90))
        self.at(3600)
        self.service.vault.forget()
        delivered=Event()
        client=self.service.client
        request=client.request

        def submit(*args):
            result=request(*args)
            delivered.set()
            return result

        self.assertFalse(self.service.recording)
        with patch.object(client,'request',side_effect=submit):
            self.service.start()
            self.assertTrue(delivered.wait(5),'Service worker did not dispatch the due event')
            self.service.close()
        event=self.service.schedule_events.list('real-mower')['events'][0]
        self.assertEqual(event['command']['status'],'accepted')
        self.assertEqual(sum(call[0]=='POST' for call in client.calls),1)

    def test_cancellation_and_command_claim_cannot_both_win(self):
        self.add(FIRST,window(60,90))
        now=self.at(3600)
        ready=Barrier(2)

        def cancel():
            ready.wait(timeout=5)
            try:
                self.service.cancel_schedule_event(FIRST,'real-mower')
                return True
            except ValueError as error:
                self.assertIn('already been processed',str(error))
                return False

        def claim():
            ready.wait(timeout=5)
            return self.service.schedule_events.claim_due(['real-mower'],now)

        with ThreadPoolExecutor(max_workers=2) as pool:
            cancelled=pool.submit(cancel)
            claimed=pool.submit(claim)
            self.assertNotEqual(cancelled.result(),bool(claimed.result()))
        event=self.entries()[FIRST]
        self.assertEqual(event['state'],'cancelled' if cancelled.result() else 'claimed')
        self.assertEqual(len(self.service.store.commands('real-mower')),0 if cancelled.result() else 1)

    def test_uncertain_scheduled_submission_is_never_retried(self):
        self.add(FIRST,window(60,90,missed='while_open'))
        self.at(3600)
        self.service.client.fail_write=True
        self.service.run_due_schedule_event()
        self.assertEqual(self.entries()[FIRST]['command']['status'],'uncertain')
        self.at(3620)
        self.service.client.fail_write=False
        self.service.run_due_schedule_event()
        self.assertEqual(len(self.writes()),1)

    def test_pause_keeps_queue_and_survives_reopening(self):
        self.add(FIRST,window(60,90,missed='while_open'))
        self.at(3600)
        control=self.service.store.set_automation_paused(True,None,self.clock.return_value)
        before=list(self.service.client.calls)
        self.service.run_due_schedule_event()
        self.assertEqual(self.service.client.calls,before)
        self.assertEqual(self.entries()[FIRST]['state'],'scheduled')

        reopened=CompanionService(Store(self.service.store.path),EventClient)
        self.addCleanup(reopened.close)
        reopened.connect('fixture-key','fixture-secret')
        self.assertEqual(reopened.store.automation_control(),control)
        reopened.run_due_schedule_event()
        self.assertEqual(reopened.schedule_event_list()['events'][0]['state'],'scheduled')
        self.assertFalse(any(call[0]=='POST' for call in reopened.client.calls))

        self.service.command(SECOND,'Pause',{})
        self.assertEqual(self.writes()[0][2],{'data':{'type':'Pause'}})
        self.at(3720)
        self.service.store.set_automation_paused(False,control['revision'],self.clock.return_value)
        self.service.run_due_schedule_event()
        self.assertEqual(self.writes()[1][2],{'data':{'type':'Park','attributes':{'duration':28}}})

    def test_pause_during_preflight_blocks_submission_even_if_resumed(self):
        self.add(FIRST,window(60,90))
        self.add(SECOND,window(120,150))
        read=self.service.client.mower
        for event_id,second,resume in ((FIRST,3600,False),(SECOND,7200,True)):
            with self.subTest(event_id=event_id):
                self.at(second)

                def pause_during_read(mid):
                    control=self.service.store.set_automation_paused(True,None,self.clock.return_value)
                    if resume:
                        self.service.store.set_automation_paused(False,control['revision'],self.clock.return_value)
                    return read(mid)

                with patch.object(self.service.client,'mower',side_effect=pause_during_read):
                    self.service.run_due_schedule_event()
                operation=self.entries()[event_id]['command']
                self.assertEqual(operation['status'],'not_sent')
                self.assertRegex(operation['message'],'[Aa]utomation')
                self.assertEqual(self.writes(),[])
                if not resume:
                    current=self.service.store.automation_control()
                    self.service.store.set_automation_paused(False,current['revision'],self.clock.return_value)

    def test_manual_hold_conflict_is_visible_until_earlier_event_is_cancelled(self):
        self.add(FIRST,window(60,90,policy='manual'))
        self.add(SECOND,window(120,150))
        self.assertEqual(self.service.schedule_event_list()['conflicts'],[
            {'kind':'manual_hold','event_id':SECOND,'with_event_id':FIRST},
        ])
        self.service.cancel_schedule_event(FIRST,'real-mower')
        self.assertEqual(self.service.schedule_event_list()['conflicts'],[])
        self.assertEqual(self.writes(),[])

    def test_global_pause_is_available_disconnected_and_resume_requires_current_revision(self):
        self.service.demo()
        self.service.vault.forget()
        with TestClient(create_app(self.service)) as api:
            initial=api.get('/api/automation-control')
            self.assertEqual(initial.status_code,200)
            self.assertFalse(initial.json()['paused'])
            paused=api.post('/api/automation-control',json={'paused':True})
            self.assertEqual(paused.status_code,200)
            self.assertTrue(paused.json()['paused'])
            stale=api.post('/api/automation-control',json={'paused':False,'expected_revision':initial.json()['revision']})
            self.assertEqual(stale.status_code,400)
            self.assertEqual(api.post('/api/automation-control',json={'paused':'false'}).status_code,422)
            self.assertEqual(api.post('/api/automation-control',json={'paused':False},headers={'Origin':'https://example.test'}).status_code,403)
            resumed=api.post('/api/automation-control',json={'paused':False,'expected_revision':paused.json()['revision']})
            self.assertEqual(resumed.status_code,200)
            self.assertFalse(resumed.json()['paused'])
            self.assertEqual(api.get('/api/schedule-events').json()['events'],[])

    def test_local_http_review_scope_duplicate_overlap_and_cancellation(self):
        self.service.vault.forget()
        values = {'request_id':FIRST,'expected_mower_id':'real-mower',**window(60,90)}
        with TestClient(create_app(self.service)) as api:
            self.assertEqual(api.get('/api/schedule-events').status_code,200)
            self.assertEqual(api.post('/api/schedule-events',json={**values,'expected_mower_id':'other-mower'}).status_code,400)
            self.assertEqual(api.post('/api/schedule-events',json={**values,'kind':'Start'}).status_code,422)
            for _ in range(2):
                saved = api.post('/api/schedule-events',json=values)
                self.assertEqual(saved.status_code,200,saved.text)
                self.assertEqual(len(saved.json()['events']),1)
            self.assertEqual(api.post('/api/schedule-events',json={**values,'request_id':SECOND,**window(75,100)}).status_code,400)
            cancelled = api.post(f'/api/schedule-events/{FIRST}/cancel',json={'expected_mower_id':'real-mower'})
            self.assertEqual(cancelled.json()['events'][0]['state'],'cancelled')
            self.at(3600)
            self.service.run_due_schedule_event()
            self.assertEqual(self.writes(),[])
