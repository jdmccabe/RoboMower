"""Synthetic yard tests. No account, saved lawn or hardware required."""
import unittest
from unittest.mock import Mock

from .continuous_route import (Domain, Navigator, passes, order, measure,
                               MISSION, DOCK, TRANSIT, HOME, PATH_START, Plan)
from .simulation import simulate, Trial, legs, emulate, LEG, WORKER


def rectangle(x,y,u,v,kind='stay_out',key='zone'):
    return dict(kind=kind,id=key,shape='polygon',points=[(x,y),(u,y),(u,v),(x,v)])


def fixture():
    return dict(revision=1,tiles=[],dock=(800,2500),entry=(2200,2500),features=[
        rectangle(0,0,13000,6000,'work_area','lawn'),
        rectangle(300,1800,1200,3000),
        rectangle(5200,0,5800,4000),
        rectangle(10600,0,11000,6000),
        dict(kind='connection',points=[(2200,2500),(800,2500)])])


class Routes(unittest.TestCase):
    def setUp(self):
        self.yard=fixture()
        self.trial=Trial(area='lawn',revision=1,speed=300,pattern='stripes',
                         runs=[[(2500,2500),(2900,2500)],[(9200,2500),(8500,2500)],
                               [(12000,1000),(12000,4500)]])

    def test_reject_unregistered_station_and_other_exclusions(self):
        for change in ('mismatch','foreign','ambiguous','unknown','outside'):
            with self.subTest(change=change), self.assertRaises(ValueError):
                y=fixture()
                if change=='mismatch':y['entry']=(2222,2500)
                if change=='foreign':y['features'].append(rectangle(1500,2300,1650,2700))
                if change=='ambiguous':y['features'].append(rectangle(700,2300,900,2700))
                if change=='unknown':y['features'].append(rectangle(7200,1800,8000,2400,'other_boundary'))
                if change=='outside':
                    y['dock']=(-100,2500)
                    y['features'][-1]['points'][1]=y['dock']
                Domain(y,'lawn')

    def test_connect_around_barrier_and_never_jump_to_island(self):
        domain=Domain(self.yard,'lawn')
        nav=Navigator(domain)
        path=nav.path((2500,2500),(9200,2500))
        self.assertGreater(max(y for _,y in path),4300)
        self.assertEqual(nav.path(path[-1],path[0]),path[::-1])
        with self.assertRaises(ValueError):
            nav.path((2500,2500),(12000,1000))
        with self.assertRaises(ValueError):
            passes(domain,[[(2500,2500),(9200,2500)]])
        with self.assertRaises(ValueError):
            passes(domain,[[(3100,2500),(3100,2500)]])
        with self.assertRaises(ValueError):
            order(self.trial.runs,domain.entry,Mock(return_value=bytes(60)))

    def test_partial_trace_misses_and_repeated_sweeps(self):
        d=Domain(self.yard,'lawn')
        def run(n):
            paths=[(TRANSIT|DOCK,[d.dock,d.entry]),
                   (0,[d.entry,(4000,2500)]*n+[d.entry]),
                   (TRANSIT|DOCK|HOME,[d.entry,d.dock])]
            plan=Plan(d,paths,0,0)
            data=list(legs(self.trial,{},paths))
            result=measure(plan,data)
            with self.assertRaises(ValueError):
                measure(plan,data[1:])
            return result
        a,b=run(1),run(2)
        self.assertGreater(a['missed_m2'],30)
        self.assertEqual(a['missed_m2'],b['missed_m2'])
        self.assertAlmostEqual(b['repeated_m2']-a['repeated_m2'],3.6*.24)

    @unittest.skipUnless((WORKER.parents[2]/'app/private/simulation/core.json').exists(),'Build ARM simulator first')
    def test_end_to_end_deterministic_around_barrier(self):
        r=simulate(self.trial,self.yard)
        self.assertEqual(r,simulate(self.trial,self.yard))
        self.assertTrue(r['returned'])
        self.assertEqual(r['runs'],1)
        self.assertEqual(r['isolated_passes'],1)
        self.assertGreater(r['disconnected_m2'],1)
        self.assertEqual(r['dock_overlap_mm'],400)
        self.assertEqual(r['missed_m2'],0)
        self.assertEqual(r['cut_mm']+r['travel_mm'],r['distance_mm'])
        tr=r['trace']
        self.assertGreater(len(tr),128)
        self.assertEqual(tr[0][2:4],list(self.yard['dock']))
        self.assertEqual(tr[-1][4:6],list(self.yard['dock']))
        self.assertTrue(all(a[4:6]==b[2:4] and a[1]<=b[0] for a,b in zip(tr,tr[1:])))
        self.assertTrue(all(r[9]&TRANSIT for r in tr if r[9]&(DOCK|HOME)))
        self.assertGreater(sum(bool(r[9]&PATH_START) for r in tr),r['passes'])
        self.assertTrue(all(max(r[2],r[4])<10600 for r in tr))

    @unittest.skipUnless((WORKER.parents[2]/'app/private/simulation/core.json').exists(),'Build ARM simulator first')
    def test_arm_pass_direction_and_discontinuity_across_batch(self):
        self.assertEqual(order([[(400,0),(500,0)],[(200,0),(100,0)]],(0,0),emulate),
                         [[(100,0),(200,0)],[(400,0),(500,0)]])
        def leg(x,mode):
            return LEG.pack(x,0,x+1,0,1,900,0,0,0,0,300,MISSION|mode)
        start=leg(0,1|TRANSIT|DOCK)
        prefix=start+b''.join(leg(x,0) for x in range(1,128))
        for data in (prefix+leg(129,0),prefix+leg(128,1),prefix+leg(128,HOME),
                     start+leg(1,HOME|TRANSIT),start+leg(1,DOCK)):
            with self.assertRaises(ValueError):
                emulate(data)
