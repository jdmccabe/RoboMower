from pathlib import Path
import tempfile
import unittest
from .store import Store
from .message_archive import MessageArchive
from .fault_map import fault_map
from .map_locations import LocationCache,local_to_geo
from .test_map_locations import snapshot,site,capture,NOW

def message(code=9,time=123456,**extra):return {'code':code,'time':time,'severity':'ERROR','latitude':45.0,'longitude':12.0,**extra}
def detail(rows):return {'status':'ready','observed_at':'2026-11-03T15:00:00+00:00','data':{'messages':rows}}

class FaultMapTests(unittest.TestCase):
    def setUp(self):
        root=Path(__file__).resolve().parents[1]/'private/test-workspaces';root.mkdir(parents=True,exist_ok=True)
        self.temp=tempfile.TemporaryDirectory(dir=root);self.addCleanup(self.temp.cleanup)
        self.store=Store(Path(self.temp.name)/'data.sqlite3');self.archive=MessageArchive(self.store)
        self.cache=LocationCache(Path(self.temp.name)/'locations');self.cache.accept(snapshot(),site(),capture(),now=NOW)

    def test_message_archiving_survives_cache_rotation_and_preserves_source_isolation(self):
        self.archive.index_cache('fixture',detail([message(),message()]))
        self.archive.index_cache('fixture',detail([message(time=234567)]))
        self.assertEqual(self.archive.recent('fixture')['total'],2)
        self.assertEqual(MessageArchive(Store(self.store.path)).recent('fixture')['total'],2)
        self.assertEqual(self.archive.recent('other')['entries'],[])
        self.assertEqual(sum(1 for _ in self.archive.iterate('fixture')),2)

    def test_projection_requires_exact_registered_mower_and_map(self):
        lat,lon=local_to_geo({'latitude':45,'longitude':12},[9000,6000])
        current=snapshot();mid=current['mower']['id'];self.archive.index_cache(mid,detail([message(latitude=lat,longitude=lon)]))
        data=self.archive.recent(mid)
        result=fault_map(current,site(),self.cache.read(current['mower']['id']),data)
        self.assertEqual(result['status'],'ready');point=result['reports'][0]['point']
        self.assertEqual(result['registration_read_at'],self.cache.view(current,site(),now=NOW)['captured_at'])
        self.assertAlmostEqual(point[0],9000,delta=20);self.assertAlmostEqual(point[1],6000,delta=20)
        other=site();other['source_sha256']='f'*64
        failed=fault_map(current,other,self.cache.read(current['mower']['id']),data)
        self.assertEqual(failed['status'],'needs_registration');self.assertIsNone(failed['reports'][0]['point'])
        self.assertIsNone(failed['registration_read_at'])

    def test_sensor_faults_are_not_physical_collisions_and_position_faults_have_unknown_duration(self):
        mid=snapshot()['mower']['id'];self.archive.index_cache(mid,detail([message(18),message(110,time=123457),message(148,time=123458),message(93,time=123459)]))
        data=self.archive.recent(mid)
        result=fault_map(snapshot(),site(),self.cache.read(snapshot()['mower']['id']),data)
        self.assertEqual(result['counts']['collision'],1);self.assertEqual(result['counts']['trapped'],0)
        self.assertEqual(result['counts']['position'],1);self.assertEqual(result['unclassified_reports'],2)
        self.assertIsNone(next(r for r in result['reports'] if r['code']==93)['duration_seconds'])

    def test_zero_missing_or_invalid_coordinates_stay_unlocated(self):
        mid=snapshot()['mower']['id'];self.archive.index_cache(mid,detail([message(latitude=0,longitude=0),message(time=123457,latitude=999),message(time=123458)]))
        data=self.archive.recent(mid)
        result=fault_map(snapshot(),site(),self.cache.read(snapshot()['mower']['id']),data)
        self.assertEqual(result['unlocated_reports'],2);self.assertEqual(len(result['reports']),3)

    def test_changed_coordinates_for_same_code_and_clock_do_not_count_as_two_events(self):
        self.archive.index_cache('fixture',detail([message()]))
        self.archive.index_cache('fixture',detail([message(latitude=46)]))
        data=self.archive.recent('fixture')
        self.assertEqual(data['total'],1);self.assertTrue(data['entries'][0]['location_ambiguous'])

    def test_another_mowers_archive_cannot_supply_reports_or_counts(self):
        self.archive.index_cache('other',detail([message()]))
        result=fault_map(snapshot(),site(),self.cache.read(snapshot()['mower']['id']),self.archive.recent('other'))
        self.assertEqual(result['reports'],[]);self.assertEqual(sum(result['counts'].values()),0)

    def test_archive_backup_stops_at_its_byte_budget_without_deleting_reports(self):
        self.archive.index_cache('fixture',detail([message()]))
        with self.assertRaisesRegex(ValueError,'budget'):self.archive.for_backup('fixture',max_bytes=1)
        self.assertEqual(self.archive.recent('fixture')['total'],1)

if __name__=='__main__':unittest.main()
