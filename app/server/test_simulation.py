import unittest
from unittest.mock import patch

from .simulation import WORKER, Trial, legs, simulate, execute, recorded_tracks
from .test_collector_map_activity import sample
from .onboard_frame import frame_id


class SimulationTests(unittest.TestCase):
    def setUp(self):
        self.trial=Trial(revision=1,speed=400,runs=[[(0,500),(2500,500)],[(5500,0),(5500,1000)]])
        self.tile=dict(x_mm=0,y_mm=0,slope_deg=10,quality='single',downhill=dict(bearing_deg=90))
        self.yard=dict(revision=1,tiles=[self.tile])

    def test_only_matching_snapshot_and_bounded_paths(self):
        with patch('server.simulation.emulate') as arm:
            with self.assertRaises(ValueError):
                simulate(self.trial,dict(revision=2))
            self.trial.runs=[[(10000001,0),(0,1)]]
            with self.assertRaises(ValueError):
                simulate(self.trial,self.yard)
            arm.assert_not_called()

    def test_body_axes_grid_crossings_and_estimate_opt_in(self):
        cells={(0,0):self.tile}
        parts=list(legs(self.trial,cells))
        self.assertEqual([l[4] for l in parts],[1000,1000,500,1000])
        self.assertEqual(parts[0][5:9],(900,100,0,100))
        self.assertEqual(parts[-1][-1],7)
        self.tile['quality']='track'
        self.assertEqual(next(legs(self.trial,cells))[-1],7)
        self.trial.estimates=True
        self.assertEqual(next(legs(self.trial,cells))[-1],9)
        self.trial.runs=[[(500,0),(500,1000)]]
        self.assertEqual(next(legs(self.trial,cells))[7:9],(100,0))

    def test_no_joins_on_gap_or_missing_fix(self):
        rows=[]
        for i in (1,2,4,5,6,7,8):
            s=sample(i)
            s['ms_raw']=i*2500
            s['readings']['position']['x_mm']=i*500
            if i==6:s['readings']['trusted']['value']=0
            rows.append((s,None))
        tracks,speed=recorded_tracks(rows,frame_id(450000000,-1000000000))
        self.assertEqual(speed,200)
        self.assertEqual([t[0][0] for t in tracks],[500,2000,3500])
        self.assertTrue(all(t[-1][-1]==2500 for t in tracks))

    @unittest.skipUnless((WORKER.parents[2]/'app/private/simulation/core.json').exists(),'Build ARM simulator first')
    def test_compiled_arm_determinism_turns_ring_wrap_and_slope(self):
        self.trial.runs=[[(0,500),(300000,500),(300000,1500)],[(50,50),(200,50)]]
        cells={(0,0):self.tile}
        result=execute(self.trial,cells)
        self.assertEqual(result,execute(self.trial,cells))
        self.assertEqual(len(result['trace']),303)
        self.assertEqual(result['distance_mm'],301150)
        self.assertEqual(result['runs'],2)
        self.assertEqual(result['pivot_ms'],1500)
        self.assertEqual(result['turn_tenths'],900)
        self.assertEqual(result['measured_mm'],1150)
        self.assertEqual(result['unknown_mm'],300000)
        self.assertLess(result['trace'][0][7],result['trace'][1][7])
        self.assertIsNone(result['trace'][1][8])
        self.assertGreater(result['duration_ms'],750000)
