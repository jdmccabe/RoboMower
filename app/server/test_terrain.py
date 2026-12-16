from copy import deepcopy
from datetime import timedelta
from pathlib import Path
import tempfile
import unittest
import math
from unittest.mock import patch
from uuid import UUID

from .map_locations import LocationCache, timestamp
from .native_telemetry import NativeTelemetry
from .store import Store
from .terrain import TerrainSurvey
from .test_map_locations import MID, NOW, STAMP, capture as locations, site, snapshot
from .test_native_telemetry import capture


def survey(number, roll, pitch, *, point=(-4500, 6500), heading=0, end_accuracy=30,
           end_heading=None, end_heading_accuracy=5, motion=0, shift_origin=0):
    start = (timestamp(STAMP)+timedelta(minutes=number)).isoformat()
    record = capture(3,start)
    record['capture_id'] = str(UUID(int=number))
    origin = next(row for row in record['context'] if row['key']=='origin')
    origin['values']['latitude']['value'] += shift_origin
    for sample in record['samples']:
        values = {row['key']:row['values'] for row in sample['queries']}
        for key in ('pose_before','pose_after'):
            for field, value in zip(('x','y','heading'),(*point,heading)):
                values[key][field]['value'] = value
        values['pose_after']['accuracyXY']['value'] = end_accuracy
        values['pose_after']['accuracyHeading']['value'] = end_heading_accuracy
        if end_heading is not None:
            values['pose_after']['heading']['value'] = end_heading
        values['mower_state']['mowerState']['value'] = 2
        values['imu_ready']['isReady']['value'] = True
        values['orientation']['roll']['value'] = roll
        values['orientation']['pitch']['value'] = pitch
        values['wheel_right_speed']['speed']['value'] = motion
    return record


class TerrainTests(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).resolve().parents[1]/'private/test-workspaces'
        root.mkdir(parents=True,exist_ok=True)
        temp = tempfile.TemporaryDirectory(dir=root)
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name)/'survey.sqlite3')
        self.native = NativeTelemetry(self.store)
        self.survey = TerrainSurvey(self.store,self.native)
        self.cache = LocationCache(Path(temp.name)/'locations')
        self.cache.accept(snapshot(),site(),locations(),now=NOW)
        self.registration = self.cache.read(MID)

    def record(self, number, roll, pitch, **options):
        row = survey(number,roll,pitch,**options)
        return self.native.accept(snapshot(),site(),self.registration,row)['capture_id']

    def references(self):
        return [self.record(1,10,-5),self.record(2,10,95),self.record(3,110,-5)]

    def calibrate(self, refs=None, expected=None):
        return self.survey.calibrate(snapshot(), refs or self.references(), 10, expected)

    def direction_references(self):
        return [self.record(1,10,-5),self.record(2,10,95,heading=400),self.record(3,-90,-5,heading=1300)]

    def calibrate_direction(self, refs=None, expected=None):
        return self.survey.calibrate(snapshot(),refs or self.direction_references(),10,expected,
            downhill_bearing_deg=350,site=site(),registration=self.registration)

    def test_native_direction_uses_explicit_poses_and_checked_cutter_geometry(self):
        ids=self.direction_references()
        refs={i:deepcopy(self.native.saved_capture(MID,i)) for i in ids}
        for ref in refs.values():
            ref['decoded']['context']['cutter_offset']={'x':193,'y':0}
            for row in ref['decoded']['samples']:
                p=row['position'];h=math.radians(p['heading_deg'])
                p['cutter_x_mm']=round(p['x_mm']+193*math.cos(h))
                p['cutter_y_mm']=round(p['y_mm']+193*math.sin(h))
        with patch.object(self.native,'saved_capture',side_effect=lambda mid,i:refs[i]):
            result=self.survey.calibrate(snapshot(),ids,10,None,native_heading_reference=True,
                                         site=site(),registration=self.registration)
            self.assertEqual(result['direction']['reference_bearing_deg'],50)
            self.assertEqual(result['direction']['source'],'native_heading_and_owner_placement')
            refs[ids[1]]['decoded']['samples'][0]['position']['cutter_x_mm']+=20
            with self.assertRaisesRegex(ValueError,'coordinate|convention'):
                self.survey.calibrate(snapshot(),ids,10,result['revision'],native_heading_reference=True,
                                      site=site(),registration=self.registration)

    def view(self, map_data=None, registration=None):
        return self.survey.view(snapshot(), map_data or site(), registration or self.registration)

    def test_reported_slope_maps_automatically_while_operating_without_saving_calibration(self):
        raw=survey(1,10,55,motion=200)
        for sample in raw['samples']:
            values={row['key']:row for row in sample['queries']}
            values['slope']['values']['slope']['value']=65
            values['mower_state']['values']['mowerState']['value']=6
        self.native.accept(snapshot(),site(),self.registration,raw)
        result=self.view()
        self.assertEqual(result['status'],'ready')
        self.assertEqual(result['measurement_source'],'mower_reported')
        self.assertIsNone(result['calibration'])
        self.assertFalse(result['direction_ready'])
        self.assertEqual(result['capture_count'],1)
        self.assertEqual(result['cells'][0]['slope_deg'],6.5)
        self.assertIsNone(self.survey.calibration(snapshot()['mower']))

    def test_reported_slope_rejects_bad_sensor_unstable_readings_and_bad_positions(self):
        for index,kind in enumerate(('sensor','ready','slope','unstable','position','origin'),1):
            raw=survey(index,10,55,shift_origin=1 if kind=='origin' else 0,end_accuracy=400 if kind=='position' else 30)
            row={item['key']:item for item in raw['samples'][0]['queries']}
            if kind=='sensor':row['sensor_ok']['values']['isOk']['value']=False
            if kind=='ready':row['imu_ready']['values']['isReady']['value']=False
            if kind=='slope':row['slope'].update(result=1,values=None)
            if kind=='unstable':row['slope']['values']['slope']['value']=250
            self.native.accept(snapshot(),site(),self.registration,raw)
        result=self.view()
        self.assertEqual(result['cells'],[])
        self.assertEqual(result['capture_count'],6)
        self.assertIsNone(result['calibration'])

    def test_stationary_calibration_and_signed_one_metre_cells(self):
        self.assertEqual(self.view()['status'],'ready')
        self.assertIsNone(self.view()['calibration'])
        calibration = self.calibrate()
        self.assertEqual(calibration['check_error_deg'],0)
        self.record(4,10,55,heading=0)
        self.record(5,70,-5,heading=950)
        result = self.view()
        self.assertEqual(result['status'],'ready')
        self.assertEqual(result['cells'],[{
            'x_mm':-5000,'y_mm':6000,'slope_deg':6.0,'observations':2,
            'spread_deg':0.0,'quality':'cross_heading',
        }])
        reopened = Store(self.store.path)
        self.assertEqual(TerrainSurvey(reopened,NativeTelemetry(reopened)).view(snapshot(),site(),self.registration),result)

    def test_rejects_moving_missing_and_overlapping_position_envelopes(self):
        self.calibrate()
        self.record(4,10,55,motion=10)
        self.record(5,10,55,end_accuracy=400)
        self.record(6,10,55,point=(-4999,6500))
        self.record(7,10,55,shift_origin=1)
        row = survey(8,10,55)
        query = next(q for q in row['samples'][0]['queries'] if q['key']=='blade_rpm')
        query.update(result=1,values=None)
        self.native.accept(snapshot(),site(),self.registration,row)
        for number, key, field in ((9,'reliable_after','isReliable'),(10,'imu_ready','isReady')):
            row = survey(number,10,55)
            query = next(q for q in row['samples'][0]['queries'] if q['key']==key)
            query['values'][field]['value'] = False
            self.native.accept(snapshot(),site(),self.registration,row)
        self.assertEqual(self.view()['cells'],[])

    def test_conflicting_observations_and_frame_changes_are_explicit(self):
        self.calibrate()
        self.record(4,10,35)
        self.record(5,10,85)
        self.assertIsNone(self.view()['cells'][0]['slope_deg'])
        self.assertEqual(self.view()['cells'][0]['quality'],'conflicting')
        edited = {**site(),'source_sha256':'b'*64}
        self.assertEqual(self.view(edited)['status'],'needs_registration')
        self.cache.accept(snapshot(),edited,locations(),now=NOW)
        verified = self.cache.read(MID)
        self.assertEqual(self.view(edited,verified)['cells'],self.view()['cells'])
        moved = deepcopy(verified)
        moved['native']['origin']['latitude'] += 1e-7
        self.assertEqual(self.view(edited,moved)['cells'],[])

    def test_bad_reference_or_stale_revision_preserves_calibration(self):
        refs = self.references()
        same_direction = self.record(4,10,95)
        wrong_angle = self.record(5,200,-5)
        for check in (same_direction,wrong_angle):
            with self.assertRaises(ValueError):
                self.calibrate([*refs[:2],check])
        first = self.calibrate(refs)
        with self.assertRaisesRegex(ValueError,'changed'):
            self.calibrate(refs)
        self.assertEqual(self.view()['calibration'],first)

    def test_direction_fits_both_signs_and_repeats_an_independent_bearing(self):
        calibration = self.calibrate_direction()
        self.assertEqual(calibration['direction']['heading_sign'],-1)
        self.assertEqual(calibration['direction']['tilt_sign'],-1)
        self.assertEqual(calibration['direction']['check_error_deg'],0)
        self.record(4,-32,37,heading=400)
        self.assertIsNone(self.view()['cells'][0]['downhill'])
        self.record(5,52,37,heading=-500)
        result = self.view()
        self.assertTrue(result['direction_ready'])
        self.assertEqual(result['cells'][0]['downhill'],{'bearing_deg':35.0,'observations':2,'spread_deg':0.0})

        reopened = Store(self.store.path)
        self.assertEqual(TerrainSurvey(reopened,NativeTelemetry(reopened)).view(snapshot(),site(),self.registration),result)
        edited = {**site(),'source_sha256':'b'*64}
        self.assertFalse(self.view(edited)['direction_ready'])
        self.cache.accept(snapshot(),edited,locations(),now=NOW)
        registered = self.cache.read(MID)
        self.assertEqual(self.view(edited,registered)['cells'],result['cells'])
        shifted = deepcopy(registered)
        shifted['native']['origin']['latitude'] = 45.0000001
        for number,roll,heading in ((6,-32,400),(7,52,-500)):
            self.native.accept(snapshot(),edited,shifted,survey(number,roll,37,heading=heading,shift_origin=1))
        shifted_view = self.view(edited,shifted)
        self.assertFalse(shifted_view['direction_ready'])
        self.assertEqual(shifted_view['cells'][0]['slope_deg'],5.9)
        self.assertNotIn('downhill',shifted_view['cells'][0])

    def test_magnitude_survives_missing_unstable_or_conflicting_direction(self):
        self.calibrate_direction()
        self.record(4,10,55,heading=400)
        self.record(5,10,55,heading=410)  # Same heading cannot corroborate a direction.
        self.record(6,70,-5,heading=-500,end_heading=-600)
        self.record(7,70,-5,heading=-500,end_heading_accuracy=51)
        self.assertIsNone(self.view()['cells'][0]['downhill'])
        self.record(8,70,-5,heading=-500)
        self.assertEqual(self.view()['cells'][0]['downhill'],{'bearing_deg':350.0,'observations':3,'spread_deg':1.0})
        self.record(9,-50,-5,heading=-500)
        cell = self.view()['cells'][0]
        self.assertEqual(cell['slope_deg'],6.0)
        self.assertIsNone(cell['downhill'])

    def test_bearings_wrap_at_north_and_stay_inside_the_directional_range(self):
        self.calibrate_direction()
        for number,roll,pitch,heading,point in (
            (4,10,55,310,(-4500,6500)),(5,70,-5,-610,(-4500,6500)),
            (6,10,15,310,(-3500,6500)),(7,30,-5,-610,(-3500,6500)),
            (8,10,100,310,(-2500,6500)),(9,115,-5,-610,(-2500,6500)),
        ):
            self.record(number,roll,pitch,heading=heading,point=point)
        north,gentle,beyond_reference = self.view()['cells']
        self.assertEqual(north['downhill'],{'bearing_deg':0.0,'observations':2,'spread_deg':2.0})
        self.assertEqual(gentle['slope_deg'],2.0)
        self.assertIsNone(gentle['downhill'])
        self.assertEqual(beyond_reference['slope_deg'],10.5)
        self.assertIsNone(beyond_reference['downhill'])

    def test_direction_requires_checked_references_and_preserves_saved_magnitude(self):
        refs = self.direction_references()
        saved = self.calibrate(refs)
        unchanged_heading = self.record(4,-90,-5,heading=400)
        inaccurate_end = self.record(5,-90,-5,heading=1300,end_heading_accuracy=51)
        for invalid,message in ((unchanged_heading,'quarter-turn'),(inaccurate_end,'reliable headings')):
            with self.assertRaisesRegex(ValueError,message):
                self.calibrate_direction([*refs[:2],invalid],saved['revision'])
        self.registration['calibration']['geographic_verified'] = False
        with self.assertRaisesRegex(ValueError,'registered EPOS frame'):
            self.calibrate_direction(refs,saved['revision'])
        self.assertEqual(self.view()['calibration'],saved)


if __name__=='__main__':
    unittest.main()
