"""Saved native quality evidence, with real parser/store and no hardware."""
from copy import deepcopy
import tempfile
from pathlib import Path
import unittest
from .collector_decode import decode
from .collector_run_quality import summarize
from .collector_runs import history
from .collector_protocol import encode_file
from .collector_store import CollectorStore,CollectorProfile
from .test_collector_delivery import DEVICE,KEY,SERIAL,MID,native_file


def rows(cycles=range(12), **kwargs):
    values=list(cycles)
    return [(s,'2026-01-01T00:00:00+00:00','ab'*32) for i in range(0,len(values),12) for s in decode(native_file(values[i:i+12],**kwargs))['samples']]

class QualityTests(unittest.TestCase):
    def test_survey_cadence_and_delayed_sample(self):
        data = rows(range(13))
        for i, (sample, _, _) in enumerate(data):
            sample['ms_raw'] = 1000 + 2535*i + (2500 if i >= 7 else 0)
        class Store:
            def boot_window(self, *args, **kwargs):
                return [{'id':'test','samples':len(data)}], 'test', data
        result = history(Store(), MID, SERIAL, None)
        sampling = result['boot_sampling']
        self.assertEqual(sampling['cadence_pairs'], 11)
        self.assertEqual(sampling['pause_count'], 1)
        self.assertEqual(sampling['pause_threshold_ms'], 3750)
        self.assertEqual(sampling['longest_run_ms'], 6*2535)
        self.assertEqual(result['run_quality']['quality_sample_ms'], 11*2535)
        self.assertEqual(result['run_quality']['inferred_interval_ms'], 2500)

    def test_legacy_segment_with_one_short_interval_stays_legacy(self):
        data = rows()
        data[0][0]['ms_raw'] += 2500
        result = summarize(data)
        self.assertEqual(result['inferred_interval_ms'], 5000)
        self.assertEqual(result['quality_sample_ms'], 10*5000)

    def test_history_window_includes_the_complete_687_sample_mowing_session(self):
        data=rows(range(687))
        class FixtureStore:
            limit=None
            def boot_window(self,mower_id,serial,selected,limit):
                self.limit=limit
                session=dict(id='fixture',last_upload_at='2026-01-01T01:00:00+00:00',samples=len(data))
                return ([session],'fixture',data)
        store=FixtureStore()
        result=history(store,MID,SERIAL,None)
        self.assertEqual(store.limit,2048)
        self.assertEqual(result['delivery']['samples_in_window'],687)
        self.assertEqual(result['delivery']['samples_in_session'],687)
        self.assertFalse(result['delivery']['window_truncated'])
        self.assertFalse(result['truncated'])
        self.assertEqual(result['run_quality']['samples'],687)
        self.assertEqual(len(result['series'][0]['points']),687)

    def test_history_window_marks_and_bounds_sessions_over_2048_samples(self):
        all_rows=rows(range(2100))
        class FixtureStore:
            def boot_window(self,mower_id,serial,selected,limit):
                session=dict(id='fixture',last_upload_at='2026-01-01T01:00:00+00:00',samples=len(all_rows))
                return ([session],'fixture',all_rows[-(limit+1):])
        result=history(FixtureStore(),MID,SERIAL,None)
        self.assertEqual(result['delivery']['samples_in_session'],2100)
        self.assertEqual(result['delivery']['samples_in_window'],2048)
        self.assertTrue(result['delivery']['window_truncated'])
        self.assertTrue(result['truncated'])
        self.assertEqual(result['series'][0]['points'][0]['sequence'],'52')
        self.assertEqual(result['run_quality']['samples'],2048)

    def test_complete_source_span_is_not_mowing_or_acceptance_credit(self):
        result=summarize(rows(range(361)))
        self.assertEqual(result['source_span_ms'],1800000)
        self.assertEqual(result['quality_sample_ms'],1800000)
        self.assertEqual(result['qualified_samples']['position'],361)
        self.assertEqual(result['field_acceptance'],'not_determined')
        for flag in ('absolute_time_qualified','terrain_qualified','cutting_credit'):self.assertFalse(result[flag])
    def test_unknown_position_sensor_and_missing_blade_do_not_receive_quality_credit(self):
        data=rows(range(4))
        data[1][0]['readings']['reliable']['value']=0
        data[2][0]['readings']['sensor_ok']['value']=0
        del data[3][0]['readings']['blade']
        result=summarize(data)
        self.assertEqual(result['quality_sample_ms'],0)
        self.assertEqual(result['qualified_samples']['position'],3)
        self.assertEqual(result['qualified_samples']['orientation'],3)
        self.assertEqual(result['qualified_samples']['blade_rpm'],3)
    def test_gaps_incomplete_records_clock_reset_and_unknown_fault_do_not_bridge(self):
        data=rows([0,1,4,5,6,7])
        data[3][0]['complete']=False
        data[4][0]['ms_raw']=data[3][0]['ms_raw']-1
        del data[4][0]['readings']['error']
        result=summarize(data)
        self.assertEqual(result['longest_quality_run_ms'],5000)
        self.assertEqual(result['quality_sample_ms'],5000)
        self.assertIsNone(result['source_span_ms'])
        self.assertTrue(any(not x['continuity_known'] for x in result['error_observations']))
    def test_fault_changes_and_repeated_fault_across_gap_are_distinct_observations(self):
        data=rows([0,1,2,5,6])
        for (row,_,_),error in zip(data,[0,12,12,12,0]):row['readings']['error']['value']=error
        observed=summarize(data)['error_observations']
        self.assertEqual([o['error'] for o in observed],[0,12,12,0])
        self.assertEqual(observed[1]['previous_error'],0)
        self.assertIsNone(observed[2]['previous_error'])
        self.assertFalse(observed[2]['continuity_known'])
        self.assertEqual(observed[-1]['previous_error'],12)
    def test_error_display_is_bounded_without_changing_source_counts(self):
        data=rows(range(100))
        for i,(row,_,_) in enumerate(data):row['readings']['error']['value']=i%2
        result=summarize(data,truncated=True)
        self.assertEqual(result['samples'],100)
        self.assertEqual(len(result['error_observations']),32)
        self.assertTrue(result['error_observations_truncated'] and result['window_truncated'])
        self.assertEqual(result['error_observations'][0]['cycle'],'68')
    def test_empty_and_single_row_have_no_inferred_duration(self):
        self.assertIsNone(summarize([])['source_span_ms'])
        result=summarize(rows([0]))
        self.assertEqual(result['quality_sample_ms'],0)
        self.assertEqual(result['source_span_ms'],0)
    def test_service_restart_and_duplicate_replay_keep_same_quality_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'inbox.sqlite3';store=CollectorStore(path)
            profiles={DEVICE:CollectorProfile(MID,SERIAL,KEY)}
            for i,cycles in enumerate((range(12),range(12,24),range(26,38))):
                packet=encode_file(DEVICE,SERIAL,i,native_file(cycles),KEY)
                store.accept(packet,profiles);store.accept(packet,profiles)
            before=history(store,MID,SERIAL,None)
            after=history(CollectorStore(path),MID,SERIAL,None)
            self.assertEqual(before,after)
            self.assertEqual(before['run_quality']['samples'],36)
            self.assertEqual(before['run_quality']['quality_sample_ms'],170000)
            self.assertEqual(before['run_quality']['longest_quality_run_ms'],115000)
            self.assertEqual(len(before['run_quality']['error_observations']),2)
            self.assertIsNone(history(store,'different',SERIAL,None)['run_quality'])

if __name__=='__main__':unittest.main()
