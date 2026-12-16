from copy import deepcopy
import unittest

from .collector_map_activity import view
from .map_locations import VERSION


def sample(cycle=1, code=0):
    return dict(complete=True, cycle=cycle, boot_identity=[1, 0], segment=(b'device', 0),
                readings=dict(origin=dict(latitude_e7=450000000, longitude_e7=-1000000000),
                              position=dict(x_mm=550, y_mm=550, accuracy_xy_mm=30),
                              ready=dict(value=1), reliable=dict(value=1), trusted=dict(value=1),
                              state=dict(value=6), activity=dict(value=3), error=dict(value=code),
                              motion=dict(speed_mm_s=200), blade=dict(measured_rpm=2500),
                              blade_state=dict(running_state=2)))


class MapActivityTests(unittest.TestCase):
    def setUp(self):
        self.snapshot = dict(source='cloud', mower=dict(id='mower', serial_number=123))
        self.site = dict(mower_id='mower', source_sha256='map', features=[
            dict(kind='work_area', shape='polygon', points=[[0, 0], [2000, 0], [2000, 2000], [0, 2000]])])
        self.registration = dict(mower_id='mower', serial_number=123, map_sha256='map',
                                 calibration=dict(frame='native_east_north_mm_matches_export', geographic_verified=True),
                                 native=dict(serial_number=123, version=VERSION, origin=dict(latitude=45, longitude=-100)))

    def result(self, samples, registration=None):
        class Inbox:
            def terrain_samples(inbox, mid, serial):
                self.assertEqual((mid, serial), ('mower', 123))
                return [(s, '2026-12-16T04:00:00+00:00') for s in samples]
        return view(self.snapshot, self.site, registration or self.registration, Inbox())

    def test_blade_samples_are_not_full_cut_credit_or_acquisition_dates(self):
        r = self.result([sample(1), sample(2)])
        self.assertEqual((r['sample_count'], len(r['cells'])), (2, 1))
        self.assertEqual(r['cells'][0]['observations'], 2)
        self.assertFalse(r['cutting_credit'])
        self.assertFalse(r['absolute_time_qualified'])
        self.assertNotIn('last_cut_at', r['cells'][0])

    def test_no_blade_off_unreliable_wrong_frame_excluded_or_fault_cut_credit(self):
        variants = []
        for key, changes in [('blade', dict(measured_rpm=0)), ('reliable', dict(value=0)),
                             ('position', dict(x_mm=550, y_mm=550, accuracy_xy_mm=999)),
                             ('origin', dict(latitude_e7=460000000, longitude_e7=-1000000000))]:
            s = sample(); s['readings'][key] = changes; variants.append(s)
        variants.append(sample(code=15))
        self.site['features'].append(dict(kind='stay_out', shape='polygon',
                                         points=[[500, 500], [600, 500], [600, 600], [500, 600]]))
        variants.append(sample())
        self.assertEqual(self.result(variants)['cells'], [])
        changed = deepcopy(self.registration); changed['map_sha256'] = 'other'
        self.assertEqual(self.result([sample()], changed)['status'], 'needs_registration')

    def test_error_episode_groups_only_consecutive_same_boot_code_and_segment(self):
        rows = [sample(1, 15), sample(2, 15), sample(3), sample(4, 15), sample(7, 15)]
        rows[-1]['readings']['reliable']['value'] = 0
        r = self.result(rows)
        self.assertEqual(len(r['incidents']), 3)
        self.assertEqual(r['incidents'][0]['category'], 'lift')
        self.assertEqual(r['incidents'][0]['point'], [550, 550])
        self.assertIsNone(r['incidents'][-1]['point'])
        self.assertEqual(r['sample_count'], 1)

    def test_fault_position_is_not_filled_using_another_origin(self):
        s = sample(1, 15); s['readings']['origin']['latitude_e7'] += 10
        self.assertEqual(self.result([s])['incidents'], [])
