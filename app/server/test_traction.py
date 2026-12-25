"""Synthetic slopes and emulator tests. No mower, saved geometry or login required."""
from tempfile import TemporaryDirectory
import unittest

from . import traction
from .simulation import WORKER, Trial, emulate, execute, simulate
from .simulation_progress import Progress, cut_prefix
from .test_route_optimizer import lawn, stripes


def tile(x,y,slope,quality='repeated'):
    return dict(x_mm=x,y_mm=y,slope_deg=slope,quality=quality)


class Terrain(unittest.TestCase):
    def test_direction_and_pivot_sweep(self):
        surface=(15,0,'measured')
        self.assertLess(traction.load(surface,0),traction.load(surface,900))
        self.assertLess(traction.load(surface,900),traction.load(surface,1800))
        self.assertEqual(traction.load(surface,1800,1800),traction.load(surface,0,-1800))
        self.assertGreater(traction.load(surface,1800,1800),traction.load(surface,0,90))
        self.assertEqual(traction.load(surface,1800),traction.load((15,None,'measured'),0))

    def test_estimates_require_opt_in(self):
        c=tile(0,0,15,'consensus')
        self.assertEqual(traction.surface(c,False,6),(6,None,'unknown'))
        self.assertEqual(traction.surface(c,True,6),(15,None,'estimated'))
        self.assertEqual(traction.surface(None,True,6),(6,None,'unknown'))
        self.assertEqual(traction.surface(tile(0,0,0),False,6),(0,None,'measured'))

    def test_incomplete_or_overspeed_reply_is_rejected(self):
        t=stripes()
        t.ground='damp'
        for raw in [b'',traction.OUTPUT.pack(301,600),traction.OUTPUT.pack(300,601)]:
            with self.assertRaises(ValueError):
                traction.run([(0,0,100,0,100,900,0,0,0,0)],[[0]*7+[300]],{},t,
                             lambda data,order:raw)


@unittest.skipUnless((WORKER.parents[2]/'app/private/simulation/core.json').exists(),'Build ARM simulator first')
class Grip(unittest.TestCase):
    def test_rate_limits_across_batches_and_grades(self):
        inputs=[(800,angle,grade,grade,460) for angle in (0,100,900,1800) for grade in range(501)]
        reply=emulate(b''.join(traction.INPUT.pack(*v) for v in inputs),order='grip')
        last=(800,600)
        for (speed,angle,drive,pivot,mu),(v,w) in zip(inputs,traction.OUTPUT.iter_unpack(reply),strict=True):
            if drive:
                self.assertLessEqual(v,last[0])
                self.assertLessEqual(w,last[1])
            last=(v,w)
            if v:
                self.assertTrue(50<=v<=speed)
                self.assertLessEqual(traction.demand(drive,v),.98*mu)
            if angle and w:
                self.assertTrue(120<=w<=600)
                self.assertLessEqual(traction.demand(pivot,w,angle),.98*mu)
            if not angle:
                self.assertEqual(w,600)

    def test_near_spin_is_not_a_viable_crawl(self):
        # Even the minimum drive speed loses 98% of motion on this grade.
        t=Trial(revision=1,speed=250,runs=[[(100,100),(100,900)]],ground='slick')
        cell=tile(0,0,14.7)
        base=traction.load(traction.surface(cell,False,0),0)
        self.assertTrue(0<traction.efficiency(traction.demand(base,50),300)<.02)
        r=execute(t,{(0,0):cell})
        self.assertEqual(r['traction']['halt']['reason'],'hold')
        self.assertEqual(r['traction']['slip_ms'],0)
        self.assertEqual(r['distance_mm'],0)

    def test_no_change_on_level_lawn(self):
        t=stripes(5000)
        y=lawn(5000)
        baseline=simulate(t,y)
        t.ground='damp'
        t.unknown_slope=0
        r=simulate(t,y)
        self.assertEqual(r['trace'],baseline['trace'])
        self.assertEqual(r['traction']['hotspots'],[])
        self.assertEqual(r['missed_m2'],0)

    def test_slip_costs_time_before_saturation_and_turn_limit_restores_motion(self):
        t=Trial(revision=1,speed=250,runs=[[(100,100),(100,600),(800,600)]],
                ground='damp',grip_control=False)
        def check(slope):
            return execute(t,{(0,0):tile(0,0,slope)})
        light=check(9)
        self.assertGreater(light['traction']['slip_degrees'],0)
        self.assertGreater(light['pivot_ms'],1500)
        self.assertIsNone(light['traction']['halt'])
        stuck=check(15)
        self.assertEqual(stuck['traction']['halt']['phase'],'pivot')
        self.assertEqual(stuck['distance_mm'],500)
        self.assertEqual(stuck['turns'],0)
        self.assertEqual(stuck['trace'][-1][6],0)
        t.grip_control=True
        slow=check(15)
        self.assertEqual(slow['traction']['limited_pivots'],1)
        self.assertIsNone(slow['traction']['halt'])
        self.assertGreater(slow['pivot_ms'],1500)
        self.assertEqual(slow['distance_mm'],1200)
        self.assertEqual(slow['traction']['steep_spin_risks'],1)

    def test_stop_before_slick_section_and_save_only_reached_swaths(self):
        t=stripes(8000)
        y=lawn(8000)
        y['tiles']=[tile(6000,3000,18)]
        t.ground='slick'
        t.unknown_slope=0
        r=simulate(t,y)
        h=r['traction']['halt']
        self.assertEqual((h['reason'],h['source'],h['phase']),('hold','measured','drive'))
        self.assertGreaterEqual(h['lead_mm'],600)
        self.assertEqual(r['trace'][-1][2:6],[h['x'],h['y']]*2)
        self.assertFalse(r['returned'])
        self.assertTrue(0<r['missed_m2']<r['reachable_m2'])
        with TemporaryDirectory() as tmp:
            ps=Progress(tmp,b'test')
            ps.remember(r,0,'fresh')
            ps.save(r['trial_id'],r['duration_ms'])
            t.history='resume'
            t.progress=1
            t.ground='firm'
            resumed=simulate(t,y,ps.read())
            self.assertAlmostEqual(resumed['saved_m2'],r['reachable_m2']-r['missed_m2'],places=5)
            self.assertTrue(resumed['returned'])
            self.assertEqual(resumed['missed_m2'],0)

    def test_unknown_steep_first_tile_no_cut_credit(self):
        t=stripes(5000)
        t.ground='damp'
        t.unknown_slope=30
        for t.grip_control in [True,False]:
            r=simulate(t,lawn(5000))
            halt=r['traction']['halt']
            self.assertEqual(halt['reason'],'hold' if t.grip_control else 'spin')
            self.assertEqual(halt['source'],'unknown')
            self.assertFalse(r['returned'])
            self.assertEqual(r['missed_m2'],r['reachable_m2'])
            self.assertEqual(r['distance_mm'],0)
            self.assertEqual(cut_prefix(r['trace'],r['duration_ms']),([],{}))
