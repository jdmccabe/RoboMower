from copy import deepcopy
from datetime import timedelta
from pathlib import Path
import tempfile
import unittest
from .native_telemetry import NativeTelemetry,decode_capture,contract,SCHEMA_SHA256
from .map_locations import LocationCache,VERSION,timestamp
from .store import Store
from .test_map_locations import snapshot,site,capture as locations,SERIAL,NOW,STAMP

def capture(sample_count=1,start_at=STAMP):
    d=contract();start=timestamp(start_at)
    selected={'origin':{'latitude':450000000,'longitude':120000000},'tower':{'x':1200,'y':2300},'entry':{'x':4500,'y':2300},
        'pose_before':{'x':9000,'y':6000,'accuracyXY':31,'accuracyHeading':5},'pose_after':{'x':9000,'y':6000,'accuracyXY':31,'accuracyHeading':5},
        'orientation':{'roll':-123,'pitch':45,'yaw':900},'ready_before':{'isReady':True},'ready_after':{'isReady':True},
        'reliable_before':{'isReliable':True},'reliable_after':{'isReliable':True},'sensor_ok':{'isOk':True},'blade_rpm':{'motor':0,'speed':0}}
    index=0
    def row(spec):
        nonlocal index
        began=start+timedelta(milliseconds=index*10);index+=1;at=start+timedelta(milliseconds=index*10)
        return {**{k:spec[k] for k in ('key','name','operation','arguments_hex')},'started_at':began.isoformat(),'observed_at':at.isoformat(),'elapsed_ms':10,'result':0,
            'values':{name:{'value':selected.get(spec['key'],{}).get(name,int(spec['arguments_hex'],16) if name in {p[0] for p in spec['inputs']} else False if kind=='bool' else 0),'units':unit} for name,kind,_,unit,_ in spec['outputs']}}
    context=[row(spec) for spec in d['context']]
    samples=[]
    for sample_index in range(sample_count):
        began=start+timedelta(milliseconds=index*10)
        queries=[row(spec) for spec in d['sample']]
        end=start+timedelta(milliseconds=index*10)
        samples.append({'index':sample_index,'started_at':began.isoformat(),'finished_at':end.isoformat(),'elapsed_ms':250,'queries':queries})
    return {'format':'robomower-native-telemetry-v1','capture_id':'c3525a1d-c1aa-4c44-9eec-7f8c12000001','status':'NATIVE_TELEMETRY_CAPTURED','identity_verified':True,
        'identity':{'serial_number':SERIAL,'version':VERSION},'schema_sha256':SCHEMA_SHA256,'captured_at':start.isoformat(),'finished_at':end.isoformat(),'context':context,
        'samples':samples}

def change(record,key,field,value):next(r for r in record['samples'][0]['queries'] if r['key']==key)['values'][field]['value']=value

class NativeTelemetryTests(unittest.TestCase):
    def setUp(self):
        root=Path(__file__).resolve().parents[1]/'private/test-workspaces';root.mkdir(parents=True,exist_ok=True)
        self.temp=tempfile.TemporaryDirectory(dir=root);self.addCleanup(self.temp.cleanup)
        self.store=Store(Path(self.temp.name)/'data.sqlite3');self.telemetry=NativeTelemetry(self.store)
        loc=LocationCache(Path(self.temp.name)/'locations');loc.accept(snapshot(),site(),locations(),now=NOW);self.registered=loc.read(snapshot()['mower']['id'])

    def test_valid_native_units_persist_without_claiming_terrain_or_cutting(self):
        record=capture();result=self.telemetry.accept(snapshot(),site(),self.registered,record);s=result['samples'][0]
        self.assertEqual(s['orientation']['roll_deg'],-12.3);self.assertEqual(s['position']['heading_accuracy_deg'],.5)
        self.assertEqual(s['point'],[9000,6000]);self.assertFalse(s['quality']['terrain_qualified']);self.assertFalse(s['quality']['cutting_credit'])
        self.assertEqual(s['blade']['measured_rpm'],0)
        self.telemetry.accept(snapshot(),site(),self.registered,record)
        reopened=NativeTelemetry(Store(self.store.path));v=reopened.view(snapshot()['mower']['id'],site()['source_sha256'])
        self.assertEqual(v['sample_count'],1);self.assertEqual(v['capture_count'],1)
        self.assertEqual(len(list(reopened.iterate(snapshot()['mower']['id']))),1)

    def test_wrong_mower_version_or_schema_rejects_the_entire_capture(self):
        for key,value in [('serial_number',SERIAL+1),('version','different')]:
            r=capture();r['identity'][key]=value
            with self.assertRaises(ValueError):decode_capture(r,snapshot(),site(),self.registered)
        r=capture();r['schema_sha256']='0'*64
        with self.assertRaises(ValueError):decode_capture(r,snapshot(),site(),self.registered)

    def test_bad_units_width_argument_and_query_order_cannot_enter_history(self):
        for alteration in ('unit','width','argument','order','time','echo'):
            r=capture();queries=r['samples'][0]['queries'];orientation=next(q for q in queries if q['key']=='orientation')
            if alteration=='unit':orientation['values']['roll']['units']='degrees'
            elif alteration=='width':orientation['values']['roll']['value']=40000
            elif alteration=='argument':next(q for q in queries if q['key']=='blade_rpm')['arguments_hex']='01'
            elif alteration=='order':queries[0],queries[1]=queries[1],queries[0]
            elif alteration=='echo':next(q for q in queries if q['key']=='blade_rpm')['values']['motor']['value']=1
            else:orientation['observed_at']='2026-11-03T01:00:00+00:00'
            with self.assertRaises(ValueError):self.telemetry.accept(snapshot(),site(),self.registered,r)

    def test_changed_map_origin_or_unreliable_position_retains_sensors_without_plotted_points(self):
        r=capture();other=site();other['source_sha256']='f'*64
        self.assertIsNone(decode_capture(r,snapshot(),other,self.registered)['samples'][0]['point'])
        shifted=deepcopy(self.registered);shifted['native']['origin']['latitude']+=1
        self.assertIsNone(decode_capture(r,snapshot(),site(),shifted)['samples'][0]['point'])
        change(r,'reliable_after','isReliable',False)
        sample=decode_capture(r,snapshot(),site(),self.registered)['samples'][0]
        self.assertIsNone(sample['point']);self.assertEqual(sample['orientation']['roll_deg'],-12.3)

    def test_running_blade_feedback_never_grants_unqualified_cutting_credit(self):
        r=capture();change(r,'blade_rpm','speed',2300);change(r,'blade_state','runningState',2)
        sample=decode_capture(r,snapshot(),site(),self.registered)['samples'][0]
        self.assertTrue(sample['blade']['feedback_running']);self.assertFalse(sample['quality']['cutting_credit'])
        r['samples'][0]['elapsed_ms']=3000
        self.assertIsNone(decode_capture(r,snapshot(),site(),self.registered)['samples'][0]['point'])

    def test_duplicate_capture_id_with_changed_payload_is_rejected_and_other_mower_hidden(self):
        r=capture();self.telemetry.accept(snapshot(),site(),self.registered,r)
        change(r,'orientation','roll',0)
        with self.assertRaises(ValueError):self.telemetry.accept(snapshot(),site(),self.registered,r)
        self.assertEqual(self.telemetry.view('other',site()['source_sha256'])['samples'],[])
        self.assertEqual(self.telemetry.view(snapshot()['mower']['id'],'f'*64)['samples'],[])

    def test_unavailable_sensor_and_partial_capture_remain_explicit(self):
        r=capture();r['status']='NATIVE_TELEMETRY_PARTIAL'
        q=next(q for q in r['samples'][0]['queries'] if q['key']=='orientation');q.update(result=1,values=None)
        result=self.telemetry.accept(snapshot(),site(),self.registered,r)
        self.assertEqual(result['status'],'partial');self.assertIsNone(result['samples'][0]['orientation']['roll_deg'])
        self.assertIn('orientation',result['samples'][0]['quality']['unavailable_getters'])
        demo=snapshot();demo['source']='demo'
        with self.assertRaises(ValueError):decode_capture(r,demo,site(),self.registered)

    def test_native_backup_is_bounded_without_deleting_saved_samples(self):
        self.telemetry.accept(snapshot(),site(),self.registered,capture())
        with self.assertRaisesRegex(ValueError,'backup budget'):self.telemetry.for_backup(snapshot()['mower']['id'],max_bytes=1)
        self.assertEqual(self.telemetry.view(snapshot()['mower']['id'],site()['source_sha256'])['sample_count'],1)

if __name__=='__main__':unittest.main()
