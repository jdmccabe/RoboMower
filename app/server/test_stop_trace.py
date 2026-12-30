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
