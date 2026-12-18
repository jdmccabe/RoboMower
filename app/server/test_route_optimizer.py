"""Offline route ranking, coverage and edit continuity."""
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from .continuous_route import TRANSIT, Domain
from .route_optimizer import rank_passes, urgency, terrain_grades
from .simulation import Trial, WORKER, emulate, simulate
from .simulation_progress import Progress, cut_prefix
from .test_continuous_route import rectangle


def lawn(width=12000):
    return dict(revision=1,dock=(600,600),entry=(1800,600),tiles=[],features=[
        rectangle(0,0,width,6000,'work_area','area'),
        dict(kind='connection',points=[(600,600),(1800,600)])])


def stripes(width=12000):
    return Trial(area='area',revision=1,pattern='stripes',optimized=True,speed=300,
                 runs=[[(x,500),(x,5500)] for x in range(500,width-399,220)])


class History(unittest.TestCase):
    def test_save_cuts_only_to_playhead_and_excludes_travel(self):
        trace=[[0,1000,0,0,800,0,0,800,None,TRANSIT],
               [1500,2500,800,0,1000,0,0,200,None,0]]
        self.assertEqual(cut_prefix(trace,1200),([],{}))
        lines,ages=cut_prefix(trace,2000)
        self.assertEqual(lines,[[(800,0),(900,0)]])
        self.assertEqual(ages,{(0,0):2000})
        with TemporaryDirectory() as tmp:
            ps=Progress(tmp,b'a')
            result=dict(trace=trace)
            ps.remember(result,0,'fresh')
            with self.assertRaises(ValueError):
                ps.save(result['trial_id'],1000)
            ps.save(result['trial_id'],2000)
            self.assertEqual(Progress(tmp,b'a').read()['clock'],2000)
            self.assertEqual(Progress(tmp,b'b').read()['lines'],[])
            with self.assertRaises(ValueError):
                ps.save(result['trial_id'],2000)

    def test_intermediate_tiles_and_provisional_data(self):
        ages={(-1,0):12,(1,0):20}
        self.assertEqual(urgency([(-500,0),(1500,0)],ages),0)
        ages[0,0]=4
        self.assertEqual(urgency([(-500,0),(1500,0)],ages),4)
        y=dict(tiles=[dict(x_mm=0,y_mm=0,quality='estimated',slope_deg=13)])
        self.assertEqual(terrain_grades(y,False),{})
        self.assertEqual(terrain_grades(y,True),{(0,0):13})


@unittest.skipUnless((WORKER.parents[2]/'app/private/simulation/core.json').exists(),'Build ARM simulator first')
class Controller(unittest.TestCase):
    def test_steep_pivot_preference_and_age_precedence(self):
        d=SimpleNamespace(dock=(100,0),entry=(100,900))
        near=[(300,900),(300,200)]
        ahead=[(100,1600),(100,1800)]
        def first(grades,ages=None):
            return next(rank_passes(d,[near,ahead],[],grades,emulate,ages))[1]
        self.assertEqual(first({(0,0):0,(0,1):0}),near)
        self.assertEqual(first({(0,0):15,(0,1):0}),ahead)
        self.assertEqual(first({(0,0):15,(0,1):0},{(0,0):10,(0,1):20}),near)
        self.assertEqual(first({(0,0):0,(0,1):0},{(0,0):10}),ahead)

    def test_map_edits_preserve_saved_work_and_skip_completed_grass(self):
        with TemporaryDirectory() as tmp:
            def run(t,y,fraction=1):
                ps=Progress(tmp,b'same frame')
                old=ps.read()
                t.progress=old['version']
                t.history='resume' if t.progress else 'fresh'
                r=simulate(t,y,old)
                self.assertEqual(r['missed_m2'],0)
                if not r.get('complete'):
                    self.assertTrue(r['returned'])
                    ps.remember(r,t.progress,t.history)
                    ps.save(r['trial_id'],int(fraction*r['duration_ms']))
                return r
            original=run(stripes(),lawn(),.45)
            edited=stripes()
            edited.keepout=(9500,3000)
            edited.runs=[l for l in edited.runs if abs(l[0][0]-9500)>1400]
            after=run(edited,lawn())
            self.assertGreater(after['saved_m2'],10)
            self.assertLess(after['cut_mm'],original['cut_mm']*.8)
            restored=run(stripes(),lawn())
            self.assertGreater(restored['saved_m2'],after['reachable_m2']-.001)
            self.assertLess(restored['cut_mm'],original['cut_mm']*.25)
            self.assertTrue(run(stripes(),lawn())['complete'])
            wider=run(stripes(14000),lawn(14000))
            self.assertGreater(wider['reachable_m2'],original['reachable_m2'])
            self.assertGreaterEqual(wider['saved_m2']+.001,original['reachable_m2'])
            self.assertTrue(run(stripes(14000),lawn(14000))['complete'])
            changed=stripes()
            changed.history='resume'
            with self.assertRaises(ValueError):
                simulate(changed,lawn(),Progress(tmp,b'different').read())

    def test_no_false_coverage_from_incompatible_area(self):
        t=stripes()
        t.keepout=(900,600)
        with self.assertRaises(ValueError):
            simulate(t,lawn())
        self.assertNotEqual(Domain(lawn(),'area').target.area,0)
