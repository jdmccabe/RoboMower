"""Detours and alternate turn sites on synthetic, local simulator inputs."""
from tempfile import TemporaryDirectory
import unittest

import shapely as g
from .continuous_route import BACKING, TRANSIT, DOCK, Domain, Plan
from .detours import relocate
from .simulation import WORKER, emulate, execute, LEG, legs, simulate
from .simulation_progress import Progress, advanced, coverage
from .test_route_optimizer import lawn, stripes
from .test_traction import tile


def scenario(degrees):
    t=stripes(8000)
    t.ground='slick'
    t.detours=True
    t.unknown_slope=0
    yard=lawn(8000)
    yard['tiles']=[tile(6000,3000,degrees)]
    return t,yard


class TurnSites(unittest.TestCase):
    def test_extension_uses_known_gentler_ground_and_stays_inside(self):
        paths=[(0,[(600,500),(1800,500)]),(TRANSIT,[(1800,500),(1800,2700)]),
               (0,[(1800,2700),(1800,3800)])]
        for limit,grades,expected in [(3500,{(1,0):16},False),
                                      (1900,{(1,0):16,(2,0):3},False),
                                      (3500,{(1,0):16,(2,0):3},True)]:
            info=dict(shifted=[])
            revised=relocate(paths,g.box(0,0,limit,4000),grades,info)
            self.assertEqual(bool(info['shifted']),expected)
            self.assertEqual(revised[0],paths[0])
            self.assertEqual(revised[-1],paths[-1])
            if expected:
                self.assertGreaterEqual(info['shifted'][0][2],2000)

    def test_short_backout_replaces_two_turns(self):
        paths=[(0,[(500,400),(500,1400)]),(TRANSIT,[(500,1400),(500,600)]),
               (0,[(500,600),(500,1800)])]
        info=dict(shifted=[])
        result=relocate(paths,g.box(0,0,2000,2000),{(0,1):14},info)
        self.assertEqual(result[1][0],TRANSIT|BACKING)
        self.assertEqual(info['backouts'],1)


@unittest.skipUnless((WORKER.parents[2]/'app/private/simulation/core.json').exists(),'Build ARM simulator first')
class Detours(unittest.TestCase):
    def test_reverse_heading_wheel_sign_and_blade_gate(self):
        t,y=scenario(0)
        d=Domain(y,t.area)
        a=d.entry
        paths=[(TRANSIT|DOCK,[d.dock,a]),(0,[a,(2800,600)]),
               (TRANSIT|BACKING,[(2800,600),a]),(TRANSIT|DOCK|128,[a,d.dock])]
        r=execute(t,{},Plan(d,paths,0,0))
        reverse=[leg for leg in r['trace'] if leg[-1]&BACKING]
        self.assertTrue(reverse)
        self.assertTrue(all(l[6]==900 and -150<=l[7]<0 and l[-1]&TRANSIT for l in reverse))
        for idx in (0,1):
            invalid=list(paths)
            mode,line=paths[idx]
            invalid[idx]=(mode|BACKING,line)
            with self.assertRaises(ValueError):
                emulate(b''.join(LEG.pack(*leg) for leg in legs(t,{},invalid)))

    def test_turn_only_strip_can_be_fully_cut(self):
        t,y=scenario(13.5)
        r=simulate(t,y)
        self.assertTrue(r['returned'])
        self.assertEqual(r['missed_m2'],0)
        self.assertGreater(r['detours']['crossings'],0)
        self.assertIsNone(r['traction']['halt'])
        for i,leg in enumerate(r['trace']):
            if 6000<=leg[2]<7000 and 3000<=leg[3]<4000:
                self.assertEqual(leg[6],r['trace'][i-1][6])

    def test_impassable_patch_detour_then_finish_without_reset(self):
        t,y=scenario(18)
        t.finish_on_damp=True
        first=simulate(t,y)
        self.assertTrue(first['returned'])
        self.assertIsNone(first['traction']['halt'])
        self.assertGreater(first['detours']['diversions'],0)
        self.assertTrue(first['detours']['deferred'])
        self.assertTrue(.57<first['missed_m2']<.65)
        self.assertAlmostEqual(first['reachable_m2'],Domain(y,t.area).target.area/1e6)
        blocked=g.box(6000,3000,7000,4000)
        for leg in first['trace']:
            self.assertTrue(blocked.disjoint(g.LineString([leg[2:4],leg[4:6]])))
        second=first['followup']
        self.assertTrue(second['returned'])
        self.assertAlmostEqual(first['missed_m2']+second['saved_m2'],first['reachable_m2'])
        self.assertEqual(second['missed_m2'],0)
        self.assertLess(second['cut_mm'],first['cut_mm']*.1)
        with TemporaryDirectory() as tmp:
            saved=Progress(tmp,b'test')
            saved.remember(first,0,'fresh')
            self.assertEqual(saved.read()['version'],0)
            saved.save(second['trial_id'],second['duration_ms'])
            history=saved.read()
            self.assertEqual(history['clock'],first['duration_ms']+second['duration_ms'])
            self.assertLess((Domain(y,t.area).target-coverage(history)).area,1)
            with self.assertRaises(ValueError):
                saved.save(first['trial_id'],first['duration_ms'])

    def test_no_automatic_weather_change_or_repeated_rim(self):
        t,y=scenario(18)
        first=simulate(t,y)
        self.assertNotIn('followup',first)
        h=advanced(None,'fresh',first['trace'],first['duration_ms'])
        t.history='resume'
        t.progress=h['version']
        repeat=simulate(t,y,h)
        self.assertTrue(repeat['deferred_only'])
        self.assertEqual(repeat['trace'],[])
        self.assertAlmostEqual(repeat['missed_m2'],first['missed_m2'])

    def test_keepout_during_both_trips_then_remove_it(self):
        t,y=scenario(18)
        t.keepout=(3500,3000)
        t.runs=[r for r in t.runs if abs(r[0][0]-3500)>1400]
        t.finish_on_damp=True
        result=simulate(t,y)
        zone=g.box(2500,2000,4500,4000)
        saved=None
        for trip in (result,result['followup']):
            self.assertTrue(trip['returned'])
            for leg in trip['trace']:
                self.assertGreaterEqual(g.LineString([leg[2:4],leg[4:6]]).distance(zone),395-1e-6)
            saved=advanced(saved,'resume',trip['trace'],trip['duration_ms'])
        self.assertEqual(result['followup']['missed_m2'],0)
        t,y=scenario(18)
        t.ground='damp'
        t.history='resume'
        t.progress=saved['version']
        resumed=simulate(t,y,saved)
        self.assertTrue(resumed['returned'])
        self.assertEqual(resumed['missed_m2'],0)
        self.assertGreater(resumed['saved_m2'],resumed['reachable_m2']*.8)

    def test_no_detour_through_station_or_impossible_grade(self):
        t,y=scenario(18)
        y['tiles']=[tile(0,0,25)]
        t.finish_on_damp=True
        result=simulate(t,y)
        self.assertFalse(result['returned'])
        self.assertEqual(result['traction']['halt']['reason'],'hold')
        self.assertEqual(result['distance_mm'],0)
        self.assertNotIn('followup',result)
