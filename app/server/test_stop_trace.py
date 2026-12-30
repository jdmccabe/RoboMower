import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from .activity import ActivityLog
from .collector_store import CollectorStore
from .phone_access import _allowed
from .stop_trace import fresh_tail, history, pending_windows, warnings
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

    def test_stale_fault_or_clear_cannot_replace_fresh_evidence(self):
        log = ActivityLog(Store(self.root/'events.sqlite3'))
        log.observe(dict(sample(300,error_code=161),source_timestamp=sample()['source_timestamp']))
        log.observe(sample(301,error_code=161))
        log.observe(dict(sample(302),connected=False))
        log.observe(dict(sample(303),source_timestamp=sample(299)['source_timestamp'],battery_percent=4))
        events = log.list('cloud','fixture')['events']
        self.assertEqual([e['kind'] for e in events if e['category']=='fault'],['fault'])
        log.observe(sample(304,activity='CHARGING'))
        clear, = [e for e in log.list('cloud','fixture')['events'] if e['kind']=='fault_cleared']
        self.assertTrue(clear['data']['across_gap'])
        self.assertEqual(clear['data']['previous_error'],161)

    def test_superseded_wifi_does_not_silence_a_newer_fault(self):
        log = ActivityLog(Store(self.root/'events.sqlite3'))
        snap = sample()
        at = snap['source_timestamp']
        for seconds in (-45,10):
            tail = dict(state=8,error=161,earliest_ms=at+1000*seconds,latest_ms=at+1000*seconds+999)
            log.observe_wifi(snap,tail,datetime.fromisoformat(sample(60)['observed_at']))
        alarm, = log.list('cloud','fixture')['events']
        self.assertTrue(alarm['notice'])
        self.assertEqual(alarm['data']['wifi']['earliest_ms'],at+10000)

    def test_wifi_fallback_needs_the_file_clock_and_never_diagnoses_physical_stop(self):
        writer = CollectorStore(self.root/'wifi.sqlite3')
        inbox = CollectorStore(writer.path,readonly=True)
        store = Store(self.root/'events.sqlite3')
        def read(sec,serial=99):
            now = datetime.fromisoformat(sample(sec)['observed_at'])
            return fresh_tail(inbox,'fixture',serial,now)
        def save(cycle,state,code,age=45,anchor=True):
            at = sample(cycle*30)
            row = series()[0]
            row.update(cycle=cycle,st_raw=1000+cycle,ms_raw=cycle*30000)
            row['readings'].update(state=dict(value=state),error=dict(value=code),
                **{k:dict(value=1) for k in ('activity','trusted','ready','reliable','sensor_ok')})
            offset = at['source_timestamp']-age*1000-row['st_raw']*1000
            digest = bytes([cycle])
            with writer.connect() as db:
                db.execute('INSERT OR IGNORE INTO collector_devices VALUES(?,?,?,?)',(b'd','fixture',99,b'p'))
                db.execute('INSERT INTO collector_files VALUES(?,?,?,?,?,?,?,?)',
                           (b'd',digest,str(cycle),at['observed_at'],1,0,b'raw',packet([row])))
                db.execute('INSERT INTO collector_samples VALUES(?,?,?,?,?,?,?,?)',
                           (b'd',9,0,1,cycle,at['observed_at'],digest,json.dumps(row)))
                if anchor:
                    db.execute('INSERT INTO collector_clock_anchors VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                        (b'd',9,0,1,cycle,row['ms_raw'],row['st_raw'],offset-999,offset,0,0,at['observed_at']))
        log = ActivityLog(store)
        old = sample(-400)
        for cycle,state,code in [(1,2,0),(2,8,161),(3,8,161),(4,2,0)]:
            save(cycle,state,code)
            tail = read(cycle*30+2)
            now = datetime.fromisoformat(sample(cycle*30+2)['observed_at'])
            self.assertIsNone(read(cycle*30+2,98))
            ActivityLog(store).observe_wifi(old,tail,now)
            ActivityLog(store).observe_wifi(old,tail,now)
            if cycle==3:
                log.observe(sample(93,error_code=161))
        events = log.list('cloud','fixture')['events']
        alarm, = [e for e in events if e['notice']]
        self.assertIn('Physical STOP unknown',alarm['title'])
        self.assertFalse(alarm['data']['cloud_fresh'])
        self.assertEqual(alarm['data']['previous']['cycle'],1)
        self.assertEqual(events[0]['data']['wifi']['state'],2)
        self.assertNotIn('raw_responses',json.dumps(events))
        self.assertFalse(store.commands('fixture'))
        save(5,8,161,age=181)
        self.assertIsNone(read(152))
        save(6,8,161,anchor=False)
        self.assertIsNone(read(182))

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
