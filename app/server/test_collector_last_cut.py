from copy import deepcopy
import unittest
from . import test_collector_map_activity as fixtures
from .collector_last_cut import view, point, timing, sweep_radius
from .onboard_frame import frame_id


class LastCutTests(unittest.TestCase):
    def setUp(self):
        base=fixtures.MapActivityTests();base.setUp()
        self.snapshot,self.site,self.registration=base.snapshot,base.site,base.registration
        self.snapshot['mower']['model']='Automower 440 iQ'
        self.site['bounds']=[0,0,2000,2000]
        self.samples=[self.make(1,400),self.make(2,900)]
        self.anchors=[dict(segment=(b'device',0),boot_identity=[1,0],cycle=2,
                           ms_raw=5000,offset_lower_ms=1700000000000,offset_upper_ms=1700000001000,cutter_offset=[193,0])]

    def make(self,cycle,x):
        s=fixtures.sample(cycle);s.update(ms_raw=cycle*2500,st_raw=100+cycle*2)
        s['readings']['position'].update(x_mm=x,heading_tenths=0,accuracy_heading_tenths=5)
        return s

    def result(self):
        owner=self
        class Store:
            def terrain_samples(self,*args):return [(s,'2099-01-01') for s in owner.samples]
            def clock_anchors(self,*args):return owner.anchors
        return view(self.snapshot,self.site,self.registration,Store())

    def cells(self,result):
        return {(c['x_mm']+(i%5)*50,c['y_mm']+(i//5)*50):t for c in result['cells'] for i,t in c['subcells']}

    def test_timed_sweep_fills_between_samples_and_rotates_cutter_offset(self):
        r=self.result();cells=self.cells(r)
        self.assertEqual(r['joined_segments'],1)
        self.assertIn((800,550),cells)
        self.assertNotIn((300,550),cells)
        self.assertTrue(all(1700000100000<t<1700000110000 for t in cells.values()))
        s=deepcopy(self.samples[0]);s['readings']['position']['heading_tenths']=900
        p=point(s,frame_id(450000000,-1000000000),[193,0],0)
        self.assertAlmostEqual(p['x'],400);self.assertAlmostEqual(p['y'],743)

    def test_unknown_clock_is_not_replaced_with_upload_time(self):
        self.anchors=[]
        r=self.result();self.assertEqual(r['status'],'needs_time_reference');self.assertEqual(r['cells'],[])

    def test_gentle_correction_joins_with_narrower_estimated_strip(self):
        self.samples[1]['readings']['position']['heading_tenths']=100
        r=self.result();self.assertEqual(r['joined_segments'],1)
        a=dict(x=0,y=0,heading=0);b=dict(x=500,y=0,heading=100)
        self.assertLess(sweep_radius(a,b),120)

    def test_sideways_slip_does_not_receive_a_connecting_strip(self):
        self.samples[1]['readings']['position'].update(x_mm=400,y_mm=1050)
        self.assertEqual(self.result()['joined_segments'],0)

    def test_other_frame_bad_fix_and_blade_off_remain_unknown(self):
        for key,values in [('origin',dict(latitude_e7=460000000,longitude_e7=-1000000000)),
                           ('position',dict(x_mm=400,y_mm=550,heading_tenths=0,accuracy_xy_mm=1000,accuracy_heading_tenths=5)),
                           ('blade_state',dict(running_state=0))]:
            self.setUp()
            for s in self.samples:s['readings'][key]=values
            self.assertEqual(self.result()['cells'],[],key)
        self.setUp();self.registration['map_sha256']='different'
        self.assertEqual(self.result()['status'],'needs_registration')

    def test_no_bridge_across_missing_cycle_turn_fault_or_unreliable_fix(self):
        for change in ('gap','turn','fault','fix'):
            self.setUp()
            if change=='gap':self.samples[1]['cycle']=3;self.anchors[0]['cycle']=3
            if change=='turn':self.samples[1]['readings']['position']['heading_tenths']=450
            if change=='fault':self.samples[1]['readings']['error']['value']=15
            if change=='fix':self.samples[1]['readings']['reliable']['value']=0
            r=self.result();self.assertEqual(r['joined_segments'],0,change)
            self.assertNotIn((800,550),self.cells(r),change)

    def test_stay_out_sliver_is_not_painted_over(self):
        self.site['features'].append(dict(kind='stay_out',shape='polygon',points=[[820,400],[830,400],[830,700],[820,700]]))
        cells=self.cells(self.result())
        self.assertNotIn((800,550),cells);self.assertIn((750,550),cells)

    def test_latest_cut_wins_even_if_old_samples_arrive_later(self):
        first=self.cells(self.result())
        older=deepcopy(self.samples)
        for s in older:s['segment']=(b'device',1)
        anchor=deepcopy(self.anchors[0]);anchor['segment']=(b'device',1)
        anchor['offset_lower_ms']-=86400000;anchor['offset_upper_ms']-=86400000
        self.samples+=older;self.anchors.append(anchor)
        self.assertEqual(self.cells(self.result()),first)

    def test_clock_jump_or_inconsistent_anchor_is_not_bridged(self):
        self.samples[1]['st_raw']+=100
        r=self.result();self.assertEqual(r['joined_segments'],0)
        self.setUp();a=deepcopy(self.anchors[0]);a['cycle']=1;a['ms_raw']=2500;a['offset_lower_ms']+=10000;a['offset_upper_ms']+=10000
        self.anchors.append(a);self.assertEqual(self.result()['cells'],[])

    def test_gradual_clock_drift_keeps_dates_available(self):
        a=deepcopy(self.anchors[0]);b=deepcopy(a);b['ms_raw']+=10000000
        b['offset_lower_ms']+=3000;b['offset_upper_ms']+=3000
        translate=timing([b,a]);self.assertIsNotNone(translate)
        self.assertEqual(translate(dict(ms_raw=a['ms_raw']+5000000)),1700000002000)
