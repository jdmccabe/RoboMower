from copy import deepcopy
import unittest
from . import test_collector_last_cut as fixtures
from .collector_visits import view, traversed


class VisitTests(unittest.TestCase):
    def setUp(self):
        f=fixtures.LastCutTests();f.setUp()
        self.snapshot,self.site,self.registration=f.snapshot,f.site,f.registration
        self.samples,self.anchors=f.samples,f.anchors
        self.site['features'][0]['points']=[[0,0],[4000,0],[4000,2000],[0,2000]]
        self.samples[1]['readings']['position']['x_mm']=2600
        for a in self.anchors:a['st_raw']=104

    def result(self):
        owner=self
        class Store:
            def terrain_samples(self,*args):return [(s,'2099-01-01') for s in owner.samples]
            def clock_anchors(self,*args):return owner.anchors
        return view(self.snapshot,self.site,self.registration,Store())

    def test_full_tiles_include_every_crossed_cell_without_cutter_offset(self):
        result=self.result()
        self.assertEqual(result['cell_size_mm'],1000)
        self.assertEqual([(c['x_mm'],c['y_mm']) for c in result['cells']],[(0,0),(1000,0),(2000,0)])
        self.assertTrue(all('last_visited_at' in c and 'subcells' not in c for c in result['cells']))

    def test_blade_off_paused_fault_and_missing_heading_are_still_visits(self):
        expected=self.result()['cells']
        for s in self.samples:
            r=s['readings'];s['complete']=False
            for k in ('blade_state','blade','motion','state','activity','error'):r.pop(k,None)
            r['position'].pop('heading_tenths');r['position'].pop('accuracy_heading_tenths')
            r['error']=dict(value=15)
        self.assertEqual(self.result()['cells'],expected)

    def test_unknown_clock_does_not_use_receipt_time(self):
        self.anchors=[]
        self.assertEqual(self.result()['cells'],[])
        self.assertEqual(self.result()['status'],'needs_time_reference')

    def test_one_conflicting_later_clock_reference_does_not_erase_prior_visits(self):
        expected=self.result()['cells']
        sample=deepcopy(self.samples[-1]);sample.update(cycle=3,ms_raw=7500,st_raw=106)
        sample['readings']['position']['x_mm']=1400;self.samples.append(sample)
        bad=deepcopy(self.anchors[0]);bad.update(cycle=3,ms_raw=7500)
        bad['st_raw']=106
        bad['offset_lower_ms']+=10000;bad['offset_upper_ms']+=10000
        self.anchors.append(bad)
        result=self.result()
        self.assertEqual(result['cells'],expected)
        self.assertEqual(result['undated_samples'],1)

    def test_elapsed_counter_recovers_visits_before_a_wall_clock_correction(self):
        # The source wall clock jumps four seconds; the elapsed counter and
        # recording identity remain continuous. A later anchor dates both.
        before=self.result()['cells']
        self.samples[1]['st_raw']+=4;self.anchors[0]['st_raw']+=4
        self.anchors[0]['offset_lower_ms']-=4000;self.anchors[0]['offset_upper_ms']-=4000
        self.assertEqual(self.result()['cells'],before)

    def test_large_wall_time_gap_cannot_be_mistaken_for_elapsed_counter_continuity(self):
        self.samples[1]['st_raw']+=7200;self.anchors[0]['st_raw']+=7200
        self.anchors[0]['offset_lower_ms']-=7200000;self.anchors[0]['offset_upper_ms']-=7200000
        result=self.result();self.assertEqual(result['undated_samples'],1)
        self.assertNotIn(0,[c['x_mm'] for c in result['cells']])

    def test_elapsed_counter_reset_without_an_anchor_stays_undated(self):
        self.samples[0]['ms_raw']=90000
        result=self.result();self.assertEqual(result['undated_samples'],1)
        self.assertNotIn(0,[c['x_mm'] for c in result['cells']])

    def test_newest_visit_wins_when_old_recording_arrives_later(self):
        expected=self.result()['cells'];old=deepcopy(self.samples)
        for s in old:s['segment']=(b'device',1)
        anchor=deepcopy(self.anchors[0]);anchor['segment']=(b'device',1)
        anchor['offset_lower_ms']-=86400000;anchor['offset_upper_ms']-=86400000
        self.samples+=old;self.anchors.append(anchor)
        self.assertEqual(self.result()['cells'],expected)

    def test_missing_cycles_bad_fixes_wrong_origin_and_position_jumps_do_not_bridge(self):
        for kind in ('cycle','fix','origin','jump'):
            self.setUp();s=self.samples[1]
            if kind=='cycle':s['cycle']=3;self.anchors[0]['cycle']=3
            if kind=='fix':s['readings']['reliable']['value']=0
            if kind=='origin':s['readings']['origin']['latitude_e7']+=10
            if kind=='jump':s['readings']['position']['x_mm']=10000
            result=self.result()
            self.assertEqual(result['connected_pairs'],0,kind)
            self.assertFalse(any(c['x_mm']==1000 for c in result['cells']),kind)

    def test_reverse_and_negative_coordinate_grid_traversal(self):
        a=dict(x=2600,y=-100,when=1000);b=dict(x=-100,y=-100,when=2000)
        self.assertEqual({(x,y) for x,y,t in traversed(a,b)},{(2,-1),(1,-1),(0,-1),(-1,-1)})

    def test_excluded_tiles_and_changed_registration(self):
        self.site['features'].append(dict(kind='stay_out',shape='polygon',points=[[1000,0],[2000,0],[2000,2000],[1000,2000]]))
        self.assertNotIn(1000,[c['x_mm'] for c in self.result()['cells']])
        self.registration['map_sha256']='different'
        self.assertEqual(self.result()['status'],'needs_registration')
