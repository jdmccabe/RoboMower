import json
import sqlite3
import unittest

from .survey_replay import saved, summarize, windows


def row(i, *, key=1, yaw=0, heading=0, speed=400, x=None, y=0):
    r = {k: dict(value=v) for k, v in dict(ready=1, trusted=1, reliable=1, sensor_ok=1,
                                          error=0, activity=2, state=6).items()}
    r.update(position=dict(x_mm=1000*i if x is None else x, y_mm=y, accuracy_xy_mm=30,
                           heading_tenths=heading, accuracy_heading_tenths=5),
             orientation=dict(yaw_tenths=yaw), motion=dict(speed_mm_s=speed),
             blade=dict(measured_rpm=0), origin=dict(longitude_e7=1, latitude_e7=2))
    return key, dict(cycle=i, ms_raw=2500*i, boot_identity=[1, 0], complete=True, readings=r)


class SurveyReplayTests(unittest.TestCase):
    def test_reverse_and_wrap(self):
        a = row(0, speed=-400, heading=900)
        b = row(1, speed=-400, heading=900, x=0, y=-1000)
        self.assertAlmostEqual(next(windows([a,b]))['position_error_mm'], 0)
        result = summarize([row(0, yaw=1700), row(1, yaw=-1690, heading=200)])
        self.assertEqual(result['same_sign'], 1)
        self.assertEqual(result['turns']['median_turn_error_deg'], 1)
        self.assertFalse(result['motion_qualified'])

    def test_large_error_stays_even_with_a_different_end_heading(self):
        out = summarize([row(0), row(1, x=90, heading=750)])
        self.assertEqual(out['straight']['max_error_mm'], 910)
        self.assertEqual(out['straight']['better_than_hold'], 0)

    def test_no_position_or_heading_feedback_between_fixes(self):
        rows = [row(i) for i in range(9)]
        rows[2] = row(2, x=8000, y=3000, heading=900)
        first, second = windows(rows, 4)
        for w in (first, second):
            self.assertEqual(w['position_error_mm'], 0)
            self.assertEqual(w['hold_error_mm'], 4000)
        rows[2][1]['readings']['error']['value'] = 161
        self.assertEqual(len(list(windows(rows, 4))), 1)

    def test_reject_quality_breaks(self):
        for name, value in [('blade', dict(measured_rpm=1)), ('trusted',dict(value=0)),
                            ('origin',dict(latitude_e7=3)), ('error',dict(value=161)),
                            ('activity',dict(value=0)), ('sensor_ok',dict(value=0))]:
            b = row(1)
            b[1]['readings'][name] = value
            self.assertEqual(list(windows([row(0),b,row(2)])), [], name)
        for change in [dict(ms_raw=3200), dict(cycle=3), dict(complete=False)]:
            key, b = row(1)
            self.assertEqual(list(windows([row(0),(key,dict(b,**change))])), [])

    def test_saved_uses_native_order_and_splits_epochs(self):
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.execute('CREATE TABLE collector_samples(device,boot,reset,epoch,cycle,payload,received_at)')
        for i in (1,0,2):
            db.execute("INSERT INTO collector_samples VALUES (1,1,0,?,?,?,'utc')",
                       (int(i==2),i,json.dumps(row(i)[1])))
        self.assertEqual(summarize(saved(db,'a','z'))['single']['count'], 1)
        db.execute('UPDATE collector_samples SET boot=2')
        with self.assertRaises(ValueError):
            list(saved(db,'a','z'))
