import json
import tempfile
import unittest
from pathlib import Path

from .activity import ActivityLog
from .collector_store import CollectorStore
from .phone_access import _allowed
from .stop_trace import history, pending_windows, warnings
from .store import Store
from .test_activity import sample


def park(kind='ParkUntilFurtherNotice'):
    at = sample()['observed_at']
    return dict(kind=kind, status='accepted', id='request', mower_id='fixture',
                submitted_at=at, created_at=at, params={})


def series():
    return [dict(cycle=i, ms_raw=i*2530, complete=True, boot_identity=[9,0],
                 readings=dict(state=dict(value=s),error=dict(value=0),
                               motion=dict(speed_mm_s=0),blade=dict(measured_rpm=0)))
            for i,s in enumerate([2,4,4,4,4,2],1)]


def packet(rows):
    return json.dumps(dict(samples=rows))


class StopTrace(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)

    def test_authenticated_inbox_across_files_and_identity(self):
        writer=CollectorStore(self.root/'received.sqlite3')
        dbread=CollectorStore(writer.path,readonly=True)
        order=park()
        with writer.connect() as db:
            db.execute('INSERT INTO collector_devices VALUES(?,?,?,?)',(b'one','fixture',99,b'profile'))
            for i,rows in enumerate([series()[:3],series()[3:]],1):
                db.execute('INSERT INTO collector_files VALUES(?,?,?,?,?,?,?,?)',
                           (b'one',bytes([i]),str(i),sample(i*30)['observed_at'],3,5060,b'raw',packet(rows)))
        out=history(dbread,'fixture',99,[order])
        hit,=out['attempts'][0]['windows']
        self.assertEqual((hit['first'],hit['last'],hit['duration_ms'],hit['all_speeds_zero']),(2,6,10120,True))
        self.assertEqual(out['state'],2)
        self.assertNotIn('readings',json.dumps(out))
        for mid,serial in [('other',99),('fixture',98),('fixture',None)]:
            self.assertFalse(history(dbread,mid,serial,[order])['attempts'])
        old={**order,'submitted_at':sample(-200)['observed_at']}
        self.assertFalse(history(dbread,'fixture',99,[old])['attempts'][0]['windows'])
        self.assertTrue(_allowed('GET','/api/stop-history'))
        self.assertFalse(_allowed('POST','/api/stop-history'))

    def test_missing_data_or_restart_cannot_join_an_attempt(self):
        for change in [dict(complete=False),dict(cycle=66),dict(boot_identity=[10,0]),dict(ms_raw=0)]:
            rows=series()
            rows[2].update(change)
            self.assertFalse(pending_windows([('receipt',packet(rows))]))
        rows=series()
        rows[2]['readings']['motion']['speed_mm_s']=5
        self.assertFalse(pending_windows([('receipt',packet(rows))])[0]['all_speeds_zero'])
        rows[-1]['readings']['state']['value']=6
        self.assertFalse(pending_windows([('receipt',packet(rows))]))

    def test_park_observation_and_battery_notices_survive_restart(self):
        store=Store(self.root/'observations.sqlite3')
        store.claim_command(park())
        for secs,level,activity in [(1,68,'NOT_APPLICABLE'),(12,67,'NOT_APPLICABLE'),
                (45,67,'NOT_APPLICABLE'),(120,20,'NOT_APPLICABLE'),(180,16,'NOT_APPLICABLE'),
                (240,9,'NOT_APPLICABLE'),(320,5,'CHARGING')]:
            log=ActivityLog(store)
            log.observe(dict(sample(secs,state='STOPPED',activity=activity),battery_percent=level))
        events=log.list('cloud','fixture')['events']
        self.assertEqual([e['kind'] for e in events if e['kind'].startswith('return_')],
                         ['return_reserve','return_reserve','return_park'])
        self.assertEqual(len(store.commands('fixture')),1)

    def test_only_fresh_relevant_requests(self):
        row=sample(20,state='STOPPED',activity='NOT_APPLICABLE')
        self.assertIn('park',warnings(row,[park('ParkAtMaintenancePoint')]))
        self.assertIn('park',warnings(row,[park('SetArea'),park()]))
        self.assertFalse(warnings(row,[park('Pause'),park()]))
        self.assertFalse(warnings(row,[dict(park(),status='rejected')]))
        self.assertFalse(warnings(row,[dict(park(),verification={'park':{'last_evidence':{'phase':'charging'}}})]))
        self.assertFalse(warnings(dict(row,connected=False),[park()]))
        self.assertFalse(warnings(dict(row,source_timestamp=sample(-300)['source_timestamp']),[park()]))
        self.assertFalse(warnings(sample(11,state='RESTRICTED',activity='PARKED_IN_CS'),[park()]))
        self.assertIn('reserve',warnings(dict(row,battery_percent=5),[]))

    def test_reserve_notices_distinguish_a_return_from_docking_and_a_hold(self):
        store = Store(self.root/'reserve.sqlite3')
        for sec,activity,state,battery in [
            (0,'MOWING','IN_OPERATION',21), (1,'MOWING','IN_OPERATION',20),
            (2,'MOWING','IN_OPERATION',19), (3,'GOING_HOME','IN_OPERATION',18),
            (4,'GOING_HOME','STOPPED',18), (5,'PARKED_IN_CS','RESTRICTED',18),
            (6,'CHARGING','RESTRICTED',18)]:
            ActivityLog(store).observe(dict(sample(sec,activity=activity,state=state),battery_percent=battery))
        events = ActivityLog(store).list('cloud','fixture')['events']
        titles = [e['title'] for e in reversed(events) if e['kind']=='return_reserve']
        self.assertEqual(len(titles),4)
        for title,phase in zip(titles,['Review return','Return in progress','Do not retry','Docked']):
            self.assertIn(phase,title)
        self.assertFalse(store.commands('fixture'))

    def test_fault_and_reserve_never_imply_route_clearance(self):
        for code in (9,10,13,14,15,20,21,78,131):
            row = dict(sample(activity='GOING_HOME',error_code=code),battery_percent=10)
            alerts = warnings(row,[])
            self.assertIn('Keep stopped',alerts['hazard'][1])
            self.assertEqual(alerts['reserve'][0],'10-hold')
            self.assertIsNone(warnings(dict(row,connected=False),[]))
            self.assertIsNone(warnings(dict(row,source_timestamp=sample(-181)['source_timestamp']),[]))
        for change in [dict(state='PAUSED'),dict(error_code=161),dict(error_code=None),
                       dict(inactive_reason='SEARCHING_FOR_SATELLITES')]:
            row = dict(sample(activity='GOING_HOME',**change),battery_percent=5)
            self.assertEqual(warnings(row,[])['reserve'][0],'5-hold')
        for value in (None,True,-1,21,float('nan')):
            self.assertNotIn('reserve',warnings(dict(sample(),battery_percent=value),[]))
