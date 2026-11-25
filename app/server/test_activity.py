from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest

from .store import Store
from .activity import ActivityLog


def sample(seconds=0, **status):
    observed=datetime(2026,11,3,15,tzinfo=timezone.utc)+timedelta(seconds=seconds)
    return {'source':'cloud','observed_at':observed.isoformat(),
            'source_timestamp':int(observed.timestamp()*1000),'mower':{'id':'fixture'},'connected':True,'battery_percent':70,
            'status':{'state':'IN_OPERATION','activity':'MOWING','inactive_reason':'NONE','error_code':0,'work_area_id':1,**status},
            'work_areas':[{'workAreaId':1,'name':'Fixture area','progress':30}]}


class ActivityTests(unittest.TestCase):
    def setUp(self):
        root=Path(__file__).resolve().parents[1]/'private/test-workspaces';root.mkdir(parents=True,exist_ok=True)
        self.temp=tempfile.TemporaryDirectory(dir=root);self.addCleanup(self.temp.cleanup)
        self.store=Store(Path(self.temp.name)/'data.sqlite3');self.log=ActivityLog(self.store)

    def events(self): return self.log.list('cloud','fixture')['events']

    def test_baseline_is_not_a_job_start_and_repeats_are_not_events(self):
        self.log.observe(sample());self.log.observe(sample(60))
        self.assertEqual([e['kind'] for e in self.events()],['baseline'])
        self.assertEqual(self.log.list('cloud','fixture')['unread'],0)

    def test_fault_transition_is_once_and_survives_restart(self):
        self.log.observe(sample());self.log.observe(sample(60,error_code=25))
        ActivityLog(Store(self.store.path)).observe(sample(120,error_code=25))
        faults=[e for e in self.events() if e['kind']=='fault']
        self.assertEqual(len(faults),1);self.assertEqual(faults[0]['data']['error_code'],25)
        self.assertEqual(self.log.list('cloud','fixture')['unread'],1)
        self.log.observe(sample(180,error_code=0))
        self.assertIn('fault_cleared',[e['kind'] for e in self.events()])

    def test_fault_episode_uses_fresh_distinct_reports_and_one_clear(self):
        self.log.observe(sample())
        first = sample(60,error_code=9)
        self.log.observe(first)
        self.log.observe({**sample(120,error_code=9),'source_timestamp':first['source_timestamp']})
        persisted = ActivityLog(Store(self.store.path))
        persisted.observe(sample(180,error_code=9))
        persisted.observe(sample(240))
        episodes = [e for e in self.events() if e['kind']=='fault_episode']
        self.assertEqual(len(episodes),1)
        self.assertFalse(episodes[0]['notice'])
        detail = episodes[0]['data']
        self.assertEqual((detail['code'],detail['beginning'],detail['observed_span_seconds'],detail['outcome']),
                         (9,'transition_observed',120,'reported_cleared'))
        self.assertEqual(detail['last_observed'],sample(180)['observed_at'])
        self.assertEqual(detail['closure_observed_at'],sample(240)['observed_at'])
        persisted.observe(sample(300,error_code=9))
        self.assertEqual(len([e for e in self.events() if e['kind']=='fault_episode']),2)

    def test_fault_episode_discontinuity_does_not_recount_a_held_error(self):
        self.log.observe(sample(0,error_code=148))
        self.log.observe({**sample(60),'connected':False})
        self.log.observe(sample(120,error_code=148))
        stale = {**sample(150),'source_timestamp':sample(100)['source_timestamp']}
        self.log.observe(stale)
        self.log.observe(sample(180,error_code=148))
        self.log.observe(sample(240))
        self.log.observe(sample(300,error_code=148))
        active, interrupted = [e['data'] for e in self.events() if e['kind']=='fault_episode']
        self.assertEqual((interrupted['beginning'],interrupted['outcome'],interrupted['observed_span_seconds']),
                         ('active_when_first_seen','observation_gap',0))
        self.assertEqual(active['beginning'],'transition_observed')
        self.assertEqual(active['outcome'],'active_at_last_report')

    def test_fault_episode_gap_and_replacement_keep_each_reported_code_separate(self):
        self.log.observe(sample(0,error_code=9))
        self.log.observe(sample(181,error_code=9))
        self.log.observe(sample(241,error_code=16))
        self.log.observe(sample(301,error_code=148))
        self.log.observe(sample(361,error_code=18))
        episodes = [e['data'] for e in self.events() if e['kind']=='fault_episode']
        self.assertEqual([(e['code'],e['outcome']) for e in episodes],
                         [(148,'different_error'),(16,'different_error'),(9,'observation_gap')])
        self.log.observe({**sample(421),'connected':False})
        self.log.observe(sample(481,error_code=9))
        newest = next(e['data'] for e in self.events() if e['kind']=='fault_episode')
        self.assertEqual(newest['beginning'],'active_when_first_seen')

    def test_gap_does_not_claim_a_completed_job_or_precise_transition_time(self):
        self.log.observe(sample())
        new=sample(3600,activity='PARKED_IN_CS');new['work_areas'][0]['progress']=100
        self.log.observe(new)
        rows=self.events()
        self.assertIn('observation_gap',[e['kind'] for e in rows])
        self.assertFalse(any(e['kind']=='area_completed' for e in rows))
        change=next(e for e in rows if e['kind']=='activity')
        self.assertTrue(change['data']['across_gap'])

    def test_completion_requires_a_known_previous_progress_below_100(self):
        self.log.observe(sample());new=sample(60);new['work_areas'][0]['progress']=100
        self.log.observe(new);self.log.observe({**new,'observed_at':sample(120)['observed_at']})
        self.assertEqual(len([e for e in self.events() if e['kind']=='area_completed']),1)

    def test_satellite_search_requires_over_600_seconds_of_observed_continuity(self):
        for seconds in range(0,601,60):self.log.observe(sample(seconds,inactive_reason='SEARCHING_FOR_SATELLITES'))
        self.assertFalse(any(e['kind']=='satellite_search' for e in self.events()))
        self.log.observe(sample(601,inactive_reason='SEARCHING_FOR_SATELLITES'))
        self.log.observe(sample(650,inactive_reason='SEARCHING_FOR_SATELLITES'))
        self.assertEqual(len([e for e in self.events() if e['kind']=='satellite_search']),1)
        self.log.observe(sample(4000,inactive_reason='SEARCHING_FOR_SATELLITES'))
        self.assertEqual(len([e for e in self.events() if e['kind']=='satellite_search']),1)

    def test_satellite_search_preserves_one_alert_and_tracks_fresh_status_changes(self):
        for seconds in [*range(0,601,60),601]:
            self.log.observe(sample(seconds,inactive_reason='SEARCHING_FOR_SATELLITES'))
        initial=next(e for e in self.events() if e['kind']=='satellite_search')
        self.assertEqual(self.log.claim_desktop('cloud','fixture',[initial['id']]),[initial['id']])
        self.log.acknowledge('cloud','fixture',[initial['id']])
        restarted=ActivityLog(Store(self.store.path))
        restarted.observe(sample(720,inactive_reason='SEARCHING_FOR_SATELLITES'))
        duplicate=sample(780,inactive_reason='SEARCHING_FOR_SATELLITES')
        duplicate['source_timestamp']=sample(720)['source_timestamp']
        restarted.observe(duplicate)
        self.assertEqual(next(e for e in self.events() if e['kind']=='satellite_search')['data']['last_observed'],
                         sample(720)['observed_at'])
        restarted.observe(sample(840))
        episodes=[e for e in self.events() if e['kind']=='satellite_search']
        self.assertEqual(len(episodes),1)
        event=episodes[0];detail=event['data']
        self.assertEqual(event['id'],initial['id'])
        self.assertEqual(event['observed_at'],initial['observed_at'])
        self.assertEqual(event['source_timestamp'],initial['source_timestamp'])
        self.assertIsNotNone(event['read_at'])
        self.assertEqual(restarted.claim_desktop('cloud','fixture',[event['id']]),[])
        self.assertEqual(detail['duration_seconds'],720)
        self.assertEqual(detail['last_observed'],sample(720)['observed_at'])
        self.assertEqual(detail['outcome'],'search_state_cleared')
        self.assertEqual(detail['closure_observed_at'],sample(840)['observed_at'])

    def test_satellite_search_gap_closes_uncertain_and_next_episode_stays_separate(self):
        for seconds in range(0,661,60):
            self.log.observe(sample(seconds,inactive_reason='SEARCHING_FOR_SATELLITES'))
        self.log.observe(sample(900))
        for seconds in range(960,1621,60):
            self.log.observe(sample(seconds,inactive_reason='SEARCHING_FOR_SATELLITES'))
        new,old=[e['data'] for e in self.events() if e['kind']=='satellite_search']
        self.assertEqual(old['outcome'],'observation_discontinuity')
        self.assertEqual(old['last_observed'],sample(660)['observed_at'])
        self.assertEqual(old['closure_observed_at'],sample(900)['observed_at'])
        self.assertEqual(new['outcome'],'last_report_searching')
        self.assertIsNone(new['closure_observed_at'])
        self.assertEqual(new['first_observed'],sample(960)['observed_at'])

    def test_deleting_an_active_satellite_search_alert_does_not_recreate_it(self):
        for seconds in range(0,661,60):
            self.log.observe(sample(seconds,inactive_reason='SEARCHING_FOR_SATELLITES'))
        event=next(e for e in self.events() if e['kind']=='satellite_search')
        with self.store.connect() as db:
            db.execute('DELETE FROM activity_events WHERE id=?',(event['id'],))
        self.log.observe(sample(720,inactive_reason='SEARCHING_FOR_SATELLITES'))
        self.log.observe(sample(780))
        self.assertFalse(any(e['kind']=='satellite_search' for e in self.events()))

    def test_cached_satellite_search_does_not_count_as_elapsed_report_time(self):
        for seconds in range(0,721,60):
            value=sample(seconds,inactive_reason='SEARCHING_FOR_SATELLITES')
            value['source_timestamp']=sample(0)['source_timestamp']
            self.log.observe(value)
        self.assertFalse(any(e['kind']=='satellite_search' for e in self.events()))

    def test_repeated_reads_do_not_bridge_a_gap_in_distinct_search_reports(self):
        for seconds in range(0,721,60):
            value=sample(seconds,inactive_reason='SEARCHING_FOR_SATELLITES')
            if 180<=seconds<=300:
                value['source_timestamp']=sample(120)['source_timestamp']
            self.log.observe(value)
        self.assertFalse(any(e['kind']=='satellite_search' for e in self.events()))

    def test_prolonged_search_uses_report_span_and_accepts_short_duplicate_runs(self):
        for seconds in range(0,721,60):
            value=sample(seconds,inactive_reason='SEARCHING_FOR_SATELLITES')
            value['source_timestamp']=sample(seconds//120*110)['source_timestamp']
            self.log.observe(value)
        rows=[event for event in self.events() if event['kind']=='satellite_search']
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['observed_at'],sample(720)['observed_at'])
        self.assertEqual(rows[0]['data']['duration_seconds'],660)

    def test_acknowledgement_is_source_and_mower_bound(self):
        self.log.observe(sample());self.log.observe(sample(60,error_code=25))
        event=next(e for e in self.events() if e['kind']=='fault')
        self.log.acknowledge('demo','fixture',[event['id']])
        self.log.acknowledge('cloud','other',[event['id']])
        self.assertEqual(self.log.list('cloud','fixture')['unread'],1)
        self.log.acknowledge('cloud','fixture',[event['id']])
        self.assertEqual(self.log.list('cloud','fixture')['unread'],0)

    def test_out_of_order_observation_cannot_rewind_cursor_or_emit_false_fault(self):
        self.log.observe(sample(120));self.log.observe(sample(60,error_code=25))
        self.assertEqual([e['kind'] for e in self.events()],['baseline'])
        other=deepcopy(sample(180,error_code=25));other['source']='demo';self.log.observe(other)
        self.assertEqual(self.log.list('demo','fixture')['events'][0]['kind'],'baseline')

    def test_observed_jobs_end_at_gaps_and_do_not_fabricate_start_or_completion(self):
        self.log.observe(sample())
        self.log.observe(sample(60,activity='CHARGING'))
        self.log.observe(sample(120,activity='MOWING'))
        self.log.observe(sample(4000,activity='CHARGING'))
        jobs=self.log.jobs('cloud','fixture')['jobs']
        self.assertEqual(len(jobs),2)
        self.assertFalse(jobs[-1]['start_known'])
        self.assertTrue(jobs[0]['start_known'])
        self.assertEqual(jobs[0]['end_reason'],'Observation gap')
        self.assertEqual(jobs[0]['last_observed_at'],sample(120)['observed_at'])

    def test_desktop_claim_is_once_across_windows_and_does_not_mark_inbox_read(self):
        self.log.observe(sample());self.log.observe(sample(60,error_code=25))
        event=next(e for e in self.events() if e['kind']=='fault')
        self.assertEqual(self.log.claim_desktop('demo','fixture',[event['id']]),[])
        self.assertEqual(self.log.claim_desktop('cloud','fixture',[event['id']]),[event['id']])
        self.assertEqual(ActivityLog(self.store).claim_desktop('cloud','fixture',[event['id']]),[])
        self.assertEqual(self.log.list('cloud','fixture')['unread'],1)

    def test_switching_mowing_areas_starts_a_separate_observed_window(self):
        self.log.observe(sample())
        self.log.observe(sample(60,work_area_id=2))
        jobs=self.log.jobs('cloud','fixture')['jobs']
        self.assertEqual([j['area_id'] for j in jobs],[2,1])
        self.assertEqual(jobs[1]['end_reason'],'Changed work area')

    def test_offline_reports_break_satellite_search_continuity(self):
        for seconds in range(0,601,60):
            value=sample(seconds,inactive_reason='SEARCHING_FOR_SATELLITES')
            if seconds==300:value['connected']=False
            self.log.observe(value)
        self.log.observe(sample(650,inactive_reason='SEARCHING_FOR_SATELLITES'))
        self.assertFalse(any(e['kind']=='satellite_search' for e in self.events()))


if __name__=='__main__':unittest.main()
