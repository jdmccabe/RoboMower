import gzip
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch
import cbor2
import decode_collector_capture as decoder


def metadata():
    def method(family,name,major,minor,fields):
        return {'family':family,'command':name,'protocol':[{'key':'msgType','value':str(major)},{'key':'subCmd','value':str(minor)}],
            'inParams':[],'outParams':[{'name':n,'type':t} for n,t in fields]}
    return {'types':[{'name':'angle','type':'sint16','postfix':'0.1 deg'},{'name':'speed','type':'sint16','postfix':'mm/s'}],
        'methods':[method('Driver','GetSpeed',5000,26,[('speed','speed')]),
            method('Orientation','GetOrientation',4958,5,[('roll','angle'),('pitch','angle'),('yaw','angle')]),
            method('Obstacle','StackPop',5372,2,[('x','sint32')])]}


def record(sequence,ms,values,ni=0):return {'sc':sequence,'st':1000000000+ms//1000,'ms':ms,'rsp':[{'ni':ni,'a':{'s':values}}]}
def compressed(records,nodes=None):
    return gzip.compress(cbor2.dumps({'swPkgVersion':'fixture','cfgPkgVersion':'fixture','nodes':nodes or [
        {'ni':0,'name':'Main','type':40,'swVersionString':decoder.VERSION}], 'recordings':records}))


class CollectorDecoderTests(unittest.TestCase):
    def test_command_ids_signed_units_and_sparse_records_are_preserved(self):
        speed=5000<<16|26;orientation=4958<<16|5
        rows=[record(10,100,{speed:struct.pack('<h',-123),orientation:struct.pack('<hhh',-22,45,-170)}),
              record(11,231185,{speed:bytes(2)})]
        result=decoder.log_records(compressed(rows),metadata())
        first=result['recordings'][0]['responses']
        self.assertEqual(first[0]['method'],'Driver.GetSpeed')
        self.assertEqual(first[0]['fields']['speed'],{'raw':-123,'unit':'mm/s'})
        self.assertEqual(first[1]['fields']['roll']['raw'],-22)
        self.assertEqual(len(result['recordings'][1]['responses']),1,'Missing orientation must not be forward-filled.')
        self.assertEqual(result['summary']['maximum_raw_ms_step'],231085)
        self.assertFalse(result['summary']['blade_measured_speed_present']);self.assertFalse(result['summary']['cutting_credit'])

    def test_clock_reset_and_sequence_gap_prevent_a_continuous_span(self):
        result=decoder.log_records(compressed([record(10,1000,{}),record(14,10,{})]),metadata())
        self.assertIsNone(result['summary']['raw_ms_span'])
        self.assertEqual([b['kind'] for b in result['summary']['counter_or_clock_breaks']],['sequence_gap_or_reset','millisecond_clock_reset_or_wrap'])

    def test_single_chain_can_omit_the_sequence_counter(self):
        rows=[record(1,10,{}),record(2,5026,{})]
        for row in rows:
            del row['sc']
        result=decoder.log_records(compressed(rows),metadata())
        self.assertEqual([row['sc_raw'] for row in result['recordings']],[None,None])
        self.assertFalse(result['summary']['native_sequence_counter_present'])
        self.assertEqual(result['summary']['raw_ms_span'],5016)
        self.assertEqual(result['summary']['counter_or_clock_breaks'],[])

    def test_missing_sequence_is_a_file_format_and_never_a_substitute_for_a_bad_counter(self):
        first=record(1,10,{})
        second=record(2,5026,{})
        del second['sc']
        with self.assertRaises(ValueError):
            decoder.log_records(compressed([first,second]),metadata())
        first['sc']=None
        with self.assertRaises(ValueError):
            decoder.log_records(compressed([first]),metadata())

    def test_foreign_versions_unknown_commands_and_bad_width_remain_raw(self):
        nodes=[{'ni':0,'name':'Main','type':40,'swVersionString':'other-version'}]
        result=decoder.log_records(compressed([record(1,10,{5000<<16|26:b'\x01\x02'})],nodes),metadata())
        item=result['recordings'][0]['responses'][0]
        self.assertNotIn('fields',item);self.assertEqual(item['raw_hex'],'0102')
        result=decoder.log_records(compressed([record(1,10,{5000<<16|26:b'\x01',123456:b'\x00'})]),metadata())
        self.assertNotIn('fields',result['recordings'][0]['responses'][0])
        self.assertIn('width',result['recordings'][0]['responses'][0]['decode_limit'])

    def test_duplicate_keys_trailing_document_tags_and_excess_depth_are_rejected(self):
        for raw in (b'\xa2\x61x\x01\x61x\x02',cbor2.dumps({})+cbor2.dumps({}),cbor2.dumps(cbor2.CBORTag(999,'x'))):
            with self.assertRaises((ValueError,cbor2.CBORDecodeError)):decoder.cbor_document(raw,1000)
        nested=[]
        for _ in range(34):nested=[nested]
        with self.assertRaises((ValueError,cbor2.CBORDecodeError)):decoder.cbor_document(cbor2.dumps(nested),1000)

    def test_truncated_bad_crc_extra_members_and_expansion_limit_are_rejected(self):
        raw=compressed([record(1,1,{})]);bad=bytearray(raw);bad[-8]^=1
        for item in (raw[:-1],bytes(bad),raw+gzip.compress(b'another'),raw+b'junk'):
            with self.assertRaises((ValueError,decoder.zlib.error)):decoder.gzip_document(item)
        with patch.object(decoder,'MAX_EXPANDED',128):
            with self.assertRaises(ValueError):decoder.gzip_document(gzip.compress(b'x'*1000))

    def test_wrong_or_repeated_response_node_is_rejected(self):
        row=record(1,1,{});row['rsp'][0]['ni']=True
        with self.assertRaises(ValueError):decoder.log_records(compressed([row]),metadata())
        row=record(1,1,{});row['rsp']*=2
        with self.assertRaises(ValueError):decoder.log_records(compressed([row]),metadata())

    def test_node_indices_are_ids_not_array_positions(self):
        nodes=[{'ni':0,'name':'Main','type':40,'swVersionString':decoder.VERSION},
            {'ni':6,'name':'MotorControl','type':39,'swVersionString':'39.9_MotorControl-App_112.1'}]
        result=decoder.log_records(compressed([record(1,1,{5000<<16|26:b'\x01\x02'},ni=6)],nodes),metadata())
        item=result['recordings'][0]['responses'][0]
        self.assertEqual(item['node'],'MotorControl');self.assertEqual(item['node_index'],6)
        self.assertNotIn('fields',item)

    def test_vendor_queue_pop_is_identified_but_never_in_sensor_allowlist(self):
        commands=[{'desc':'Obstacle.StackPop()','msgType':'5372','subCmd':'2','payload':'','expectedRsp':'00000000'},
            {'desc':'Driver.GetSpeed()','msgType':'5000','subCmd':'26','payload':'','expectedRsp':'0000'}]
        raw=cbor2.dumps({'fileType':'GenericDataCollector','nodes':[{'name':'Main','type':40,'tifDefinitionFile':decoder.VERSION,'commands':commands}]})
        result=decoder.command_config(raw,metadata(),{(5000,26,b'')})
        self.assertEqual(result['commands'][0]['known_side_effect'],'removes obstacle queue entry')
        self.assertFalse(result['commands'][0]['in_audited_sensor_allowlist'])
        self.assertTrue(result['commands'][1]['in_audited_sensor_allowlist'])

    def test_capture_identity_file_hash_and_directory_are_checked_before_decode(self):
        root=decoder.ROOT/'private/onboard-logging-20261103';root.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=root) as directory:
            folder=Path(directory);path=folder/'lona-timer.jbor'
            raw=cbor2.dumps({'fileType':'GenericDataCollector','nodes':[{'name':'Main','type':40,'tifDefinitionFile':decoder.VERSION,'commands':[]}]})
            path.write_bytes(raw)
            capture={'status':'NATIVE_COLLECTOR_FILES_COPIED','identity_verified':True,'metadata_sha256':decoder.MODEL_SHA,
                'transport':{'queries':[{'name':'node_version','result':0,'text':decoder.VERSION},{'name':'serial','result':0,'value':123}]},
                'downloads':[{'local_path':str(path),'mower_path':'Configs/LonaTimerData_emb.jbor','bytes':len(raw),'sha256':decoder.sha(raw)}]}
            report=folder/'result.json';report.write_text(json.dumps(capture))
            self.assertEqual(decoder.inspect_capture(folder,123,metadata())['hardware_requests'],0)
            with self.assertRaises(ValueError):decoder.inspect_capture(folder,124,metadata())
            path.write_bytes(bytes([raw[0]^1])+raw[1:])
            with self.assertRaisesRegex(ValueError,'hash'):decoder.inspect_capture(folder,123,metadata())
            path.write_bytes(raw);capture['downloads'][0]['local_path']=str(decoder.ROOT/'native_telemetry_schema.json');report.write_text(json.dumps(capture))
            with self.assertRaisesRegex(ValueError,'escaped'):decoder.inspect_capture(folder,123,metadata())


if __name__=='__main__':unittest.main()
