from copy import deepcopy
from datetime import timedelta
from pathlib import Path
import tempfile
import unittest
from uuid import UUID

from .cutting_coverage import CuttingCoverage, footprint
from .map_locations import LocationCache, timestamp
from .native_telemetry import NativeTelemetry
from .store import Store
from .test_map_locations import MID, NOW, STAMP, capture as locations, site, snapshot
from .test_native_telemetry import capture


def cutting_capture(number, *, start=(125,125), rpm=2400, activity=3, accuracy=25, speed=400):
    began = (timestamp(STAMP)+timedelta(minutes=number)).isoformat()
    record = capture(3,began)
    record['capture_id'] = str(UUID(int=number))
    for i, sample in enumerate(record['samples']):
        x, y = start[0]+100*i, start[1]
        fields = {row['key']:row['values'] for row in sample['queries']}
        for key, values in {
            'pose_before':{'x':x-10,'y':y}, 'pose_after':{'x':x+10,'y':y},
            'cutter_position':{'x':x,'y':y,'accuracy':accuracy},
            'driver_speed':{'speed':speed}, 'wheel_left_speed':{'speed':speed}, 'wheel_right_speed':{'speed':speed},
            'blade_rpm':{'speed':rpm}, 'blade_state':{'runningState':2}, 'mower_state':{'mowerState':6},
            'mower_activity':{'mowerActivity':activity},
        }.items():
            for field, value in values.items():
                fields[key][field]['value'] = value
    return record


class CuttingCoverageTests(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).resolve().parents[1]/'private/test-workspaces'
        root.mkdir(parents=True,exist_ok=True)
        temp = tempfile.TemporaryDirectory(dir=root)
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name)/'coverage.sqlite3')
        self.native = NativeTelemetry(self.store)
        self.coverage = CuttingCoverage(self.store,self.native)
        self.cache = LocationCache(Path(temp.name)/'locations')
        self.cache.accept(snapshot(),site(),locations(),now=NOW)
        self.registration = self.cache.read(MID)

    def record(self, number, **options):
        row = cutting_capture(number,**options)
        return self.native.accept(snapshot(),site(),self.registration,row)

    def qualify(self, number=1, width=240, margin=20, expected=None):
        cid = str(UUID(int=number))
        return self.coverage.calibrate(snapshot(),site(),self.registration,cid,width,margin,expected)

    def view(self, map_data=None, registration=None):
        return self.coverage.view(snapshot(),map_data or site(),registration or self.registration)

    def test_full_subcell_containment_and_negative_coordinates(self):
        self.assertEqual(list(footprint(-25,-25,40)),[(-1,-1)])
        self.assertEqual(list(footprint(-25,-25,35)),[])

    def test_last_cut_is_partial_at_25_cm_and_survives_reopen_and_area_edit(self):
        self.record(1,start=(-375,125))
        self.assertEqual(self.view()['status'],'needs_calibration')
        self.qualify()
        self.record(2,start=(-375,125))
        result = self.view()
        self.assertEqual(result['status'],'ready')
        self.assertEqual(result['registration_read_at'],self.registration['native']['read_at'])
        self.assertEqual(result['cell_size_mm'],250)
        self.assertTrue(all(0 < len(cell['subcells']) < 25 for cell in result['cells']))
        self.assertLess(result['cells'][0]['x_mm'],0)
        for cell in result['cells']:
            for _, last in cell['subcells']:
                self.assertGreaterEqual(last,int((timestamp(STAMP)+timedelta(minutes=2)).timestamp()*1000))
        reopened = Store(self.store.path)
        self.assertEqual(CuttingCoverage(reopened,NativeTelemetry(reopened)).view(snapshot(),site(),self.registration),result)
        edited = {**site(),'source_sha256':'b'*64}
        self.assertEqual(self.view(edited)['status'],'needs_registration')
        self.assertIsNone(self.view(edited)['registration_read_at'])
        self.cache.accept(snapshot(),edited,locations(),now=NOW)
        verified = self.cache.read(MID)
        after = self.view(edited,verified)
        self.assertEqual(after['registration_read_at'],verified['native']['read_at'])
        self.assertEqual(after['cells'],result['cells'])
        moved = deepcopy(verified)
        moved['native']['origin']['latitude'] += 1e-7
        self.assertEqual(self.view(edited,moved)['cells'],[])

    def test_bad_evidence_and_unsampled_intervals_leave_ground_unknown(self):
        self.record(1)
        self.qualify()
        before = self.view()['cells']
        self.record(2,start=(3000,125),rpm=0)
        self.record(3,start=(3500,125),activity=4)
        self.record(4,start=(4000,125),accuracy=110)
        self.record(5,start=(4500,125),speed=500)
        row = cutting_capture(6,start=(5000,125))
        for sample in row['samples']:
            next(q for q in sample['queries'] if q['key']=='reliable_after')['values']['isReliable']['value'] = False
        self.native.accept(snapshot(),site(),self.registration,row)
        self.assertEqual(self.view()['cells'],before)
        self.record(7,start=(10000,125))
        self.assertFalse(any(500 < cell['x_mm'] < 9500 for cell in self.view()['cells']))

    def test_recalibration_keeps_earlier_footprints_and_rejects_stale_revision(self):
        self.record(1)
        first = self.qualify()
        before = self.view()['cells']
        self.record(2,start=(3000,125),rpm=0)
        with self.assertRaises(ValueError):
            self.qualify(2,expected=first['revision'])
        self.record(3,start=(5025,125))
        with self.assertRaisesRegex(ValueError,'changed'):
            self.qualify(3)
        self.qualify(3,width=200,expected=first['revision'])
        self.assertEqual([cell for cell in self.view()['cells'] if cell['x_mm']<1000],before)
        self.assertTrue(any(cell['x_mm']>=4750 for cell in self.view()['cells']))

    def test_comparison_rebuilds_each_window_before_latest_cut_collapses_the_history(self):
        self.record(1)
        self.qualify()
        first = self.view()['cells']
        self.record(1441)
        self.record(1442,start=(1025,125))
        self.record(1443,start=(3025,125),rpm=0)
        day = timestamp(STAMP).date()
        later = day+timedelta(days=1)
        result = self.coverage.compare(snapshot(),site(),self.registration,site(),(day,day),(later,later))
        self.assertEqual(result['status'],'ready')
        self.assertEqual(result['windows']['a']['cells'],first)
        self.assertEqual(result['windows']['b']['cells'],self.view()['cells'])
        self.assertNotEqual(result['windows']['a']['cells'],result['windows']['b']['cells'])
        self.assertTrue(all(cell['x_mm']<1500 for cell in result['windows']['b']['cells']))
        self.assertEqual(result['windows']['a']['through_day'],day.isoformat())
        with self.assertRaisesRegex(ValueError,'start date'):
            self.coverage.compare(snapshot(),site(),self.registration,site(),(later,day),(later,later))

    def test_saved_revision_comparison_requires_evidence_of_the_same_frame(self):
        self.record(1)
        profile = self.qualify()
        original = site()
        edited = {**original,'source_sha256':'b'*64}
        self.cache.accept(snapshot(),edited,locations(),now=NOW)
        registration = self.cache.read(MID)
        day = timestamp(STAMP).date()
        def compare(current,earlier):
            return self.coverage.compare(snapshot(),edited,current,earlier,(day,day),(day,day))
        ready = compare(registration,original)
        self.assertEqual(ready['status'],'ready')
        self.assertEqual(ready['windows']['a']['map_sha256'],original['source_sha256'])
        self.assertEqual(ready['calibration_revision'],profile['revision'])
        self.assertEqual(ready['windows']['a']['cells'],ready['windows']['b']['cells'])
        moved = deepcopy(registration)
        moved['native']['origin']['latitude'] += 1e-7
        for rejected in (compare(moved,original),compare(registration,{**original,'source_sha256':'c'*64})):
            self.assertEqual(rejected['status'],'unverified_revision')
            self.assertNotIn('windows',rejected)
        self.assertEqual(compare(self.registration,original)['status'],'needs_registration')


if __name__=='__main__':
    unittest.main()
