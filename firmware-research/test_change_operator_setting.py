"""Only the reviewed native operator setting may be changed once."""
import struct
import time
import unittest
from uuid import uuid4
from copy import deepcopy
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock,patch

from ble_status import frame
import change_operator_setting as edit


class OperatorSettingTests(unittest.TestCase):
    def session(self,setting='eco_mode',expected=True,value=False):
        session=edit.OperatorEditSession(None,{'setting':setting,'expected_value':expected,'value':value})
        session.identity_verified=True;session.operator_verified=True;session.setting_observed_at=time.monotonic()
        return session

    def packet(self,session,payload=None):
        return frame(session.channel,b'\0\xaf'+struct.pack('<HHH',*session.spec['method']['operation'],1)+
            (session.write_payload if payload is None else payload))

    def test_every_fixed_field_has_one_exact_typed_setter(self):
        choices={'lighting_scheme':(1,0),'error_flashing':(True,False),'automatic_timer_enabled':(True,False),
            'automatic_timer_sensitivity':(2,0),'eco_mode':(True,False),'mower_house':(False,True)}
        self.assertEqual(set(edit.definitions()['settings']),set(choices))
        for setting,(expected,value) in choices.items():
            session=self.session(setting,expected,value)
            current={session.spec['field']:expected}
            if session.spec['availability_field']:current[session.spec['availability_field']]=True
            session.arm_change(current)
            actual=session.prepare_request(self.packet(session))
            self.assertEqual(actual[18:-2],bytes((int(value),)),setting)
            self.assertTrue(session.setting_sent)
            with self.assertRaises(RuntimeError):session.prepare_request(self.packet(session))

    def test_scalar_validation_does_not_coerce_bool_enum_or_text(self):
        for params in ({'setting':'eco_mode','expected_value':True,'value':1},
            {'setting':'lighting_scheme','expected_value':1,'value':False},
            {'setting':'lighting_scheme','expected_value':1,'value':4},
            {'setting':'automatic_timer_sensitivity','expected_value':2,'value':'0'},
            {'setting':'unknown','expected_value':True,'value':False},
            {'setting':'eco_mode','expected_value':True,'value':False,'pin':'1234'}):
            with self.assertRaises(RuntimeError):edit.validate_params(params)

    def test_identity_operator_preflight_age_and_expected_value_guard_write(self):
        for kind in ('identity','operator','age','value','availability'):
            session=self.session('error_flashing');current={'available':True,'errorIndicationEnabled':True}
            if kind=='identity':session.identity_verified=False
            if kind=='operator':session.operator_verified=False
            if kind=='age':session.setting_observed_at-=6
            if kind=='value':current['errorIndicationEnabled']=False
            if kind=='availability':current['available']=False
            with self.assertRaises(RuntimeError,msg=kind):session.arm_change(current)

    def test_another_setting_and_privileged_or_motion_requests_are_refused(self):
        session=self.session();session.arm_change({'ecoModeEnabled':True})
        for major,minor,data in ((4722,3,b'\0'),(4710,4,b'\2'),(4664,10,b'\2'),(5296,8,b''),(4586,4,b'')):
            packet=frame(session.channel,b'\0\xaf'+struct.pack('<HHH',major,minor,len(data))+data)
            with self.assertRaises(RuntimeError):session.prepare_request(packet)
        with self.assertRaises(RuntimeError):session.prepare_request(self.packet(session,b'\1'))

    def test_schema_matches_the_exact_operator_metadata(self):
        if not edit.MODEL.is_file():self.skipTest('The private source metadata is unavailable.')
        edit.audit_metadata()


class WorkflowTests(unittest.IsolatedAsyncioTestCase):
    async def run_case(self,params=None,*,changed_before=False,changed_after_login=False,reject_pin=False,
            lost_ack=False,readback_failure=False,reject_setting=False,state=2,require_stopped=True,request_id='fixture'):
        params=params or {'setting':'eco_mode','expected_value':True,'value':False}
        values={'Headlights.GetAllSettings':{'available':True,'errorIndicationEnabled':True,'scheme':0},
            'Autotimer.GetAllSettings':{'available':True,'enabled':True,'sensitivity':2},
            'SpotCutting.GetAllSettings':{'available':True,'enabled':False,'sensitivity':2},
            'ChargingStation.GetEcoModeEnabled':{'ecoModeEnabled':True},
            'ChargingStation.GetMowerHouseInstalled':{'mowerHouseInstalled':True}}
        class Client:
            def __init__(self,*args,**kwargs):pass
            async def __aenter__(self):return self
            async def __aexit__(self,*args):pass
            start_notify=AsyncMock();stop_notify=AsyncMock()
        class Session(edit.OperatorEditSession):
            instances=[]
            def __init__(self,client,parameters):
                super().__init__(client,parameters);self.channel=1;self.level=0;self.calls=[];self.writes=0
                self.data=deepcopy(values);self.instances.append(self)
                if changed_before:self.data[self.spec['getter']][self.spec['field']]=1
            async def read_status(self,*args,**kwargs):
                self.report['queries']=[{'result':0,'text':edit.VERSION},{'result':0,'payload_hex':'01000000','value':1}]
            async def getter(self,spec):
                operation=tuple(spec['operation']);self.calls.append(operation)
                packet=frame(self.channel,b'\0\xaf'+struct.pack('<HHH',*operation,0))
                self.report['sent_packets'].append(self.prepare_request(packet).hex())
                if operation==(4664,15):self.level=0
                if readback_failure and self.setting_sent and operation[0]!=4664:raise TimeoutError('1234')
                fields=self.data.get(spec['name'],{'loginLevel':self.level,'operatorPin':2,'operator':2,'service':2,'advanced':2,'mowerState':state})
                at=edit.now()
                return {'name':spec['name'],'key':spec['key'],'operation':spec['operation'],'arguments_hex':'',
                    'started_at':at,'observed_at':at,'elapsed_ms':0,'result':0,
                    'values':{name:{'value':fields[name],'units':unit} for name,_,_,unit,_ in spec['outputs']}}
            async def enter_pin(self):
                packet=self.prepare_request(frame(self.channel,b'\0\xaf'+struct.pack('<HHH',4664,4,2)+self.pin_payload))
                self.report['sent_packets'].append({'operation':[4664,4],'transaction_id':packet[11],'payload':'REDACTED'})
                self.pin_payload=None;self.level=0 if reject_pin else 1
                if changed_after_login:self.data[self.spec['getter']][self.spec['field']]=1
                return 1 if reject_pin else 0
            async def write_setting(self):
                packet=self.prepare_request(frame(self.channel,b'\0\xaf'+struct.pack('<HHH',*self.spec['method']['operation'],1)+self.write_payload))
                self.report['sent_packets'].append(packet.hex());self.writes+=1
                if reject_setting:return 1
                self.data[self.spec['getter']][self.spec['field']]=self.params['value']
                if lost_ack:raise TimeoutError('1234')
                return 0
            close_link=AsyncMock()
        record={'request_id':request_id,'setter_result':None,'captured_at':edit.now()}
        with TemporaryDirectory() as directory,patch.object(edit,'BleakClient',Client),patch.object(edit,'OperatorEditSession',Session),\
                patch.object(edit.asyncio,'sleep',AsyncMock()):
            try:await edit.capture(record,Path(directory)/'result.json','00:00:00:00:00:01',1,params,'1234',require_stopped)
            except RuntimeError:record['failed']=True
        # A real timestamp/UUID/hash may legitimately contain the four fake
        # PIN digits. Check credential frames, then omit only those metadata
        # formats when checking for leaked exception text or PIN fields.
        for packet in record.get('transport',{}).get('sent_packets',[]):
            if isinstance(packet,str):
                raw=bytes.fromhex(packet)
                if len(raw)>=20 and raw[8]==1:self.assertNotEqual(struct.unpack_from('<HH',raw,12),(4664,4))
        def without_metadata(value):
            if isinstance(value,dict):return {key:without_metadata(item) for key,item in value.items()}
            if isinstance(value,list):return [without_metadata(item) for item in value]
            if isinstance(value,str) and (re.fullmatch(r'\d{4}-\d{2}-\d{2}T[0-9:.+Z-]+',value)
                or re.fullmatch(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}',value)
                or re.fullmatch(r'[0-9a-f]{24,}',value)):
                return '<metadata>'
            return value
        self.assertFalse('1234' in json.dumps(without_metadata(record)),'A fake PIN or credential-bearing error leaked into the result')
        return record,Session.instances[0]

    async def test_all_six_changes_have_fresh_readback_and_logout(self):
        changes={'lighting_scheme':(0,3),'error_flashing':(True,False),'automatic_timer_enabled':(True,False),
            'automatic_timer_sensitivity':(2,0),'eco_mode':(True,False),'mower_house':(True,False)}
        for setting,(expected,value) in changes.items():
            with self.subTest(setting=setting):
                record,session=await self.run_case({'setting':setting,'expected_value':expected,'value':value})
                self.assertEqual(session.writes,1);self.assertTrue(record['pin_submitted_once']);self.assertTrue(record['logout_sent_once'])
                self.assertEqual(record['setter_result'],0)
                self.assertTrue('write_prepared_at' in record,'Missing native write-preparation timestamp')
                self.assertLessEqual(record['before_snapshot']['finished_at'],record['write_prepared_at'])
                self.assertLessEqual(record['write_prepared_at'],record['after_snapshot']['captured_at'])
                observed=record['after_snapshot']['queries'][-1]['values'][session.spec['field']]['value']
                self.assertIs(type(observed),type(value));self.assertEqual(observed,value)
                self.assertEqual(record['auth']['level_after_logout']['values']['loginLevel']['value'],0)

    async def test_already_set_changed_preflight_and_not_stopped_need_no_pin(self):
        noop,session=await self.run_case({'setting':'eco_mode','expected_value':True,'value':True})
        self.assertTrue(noop['already_set']);self.assertFalse(session.login_attempted);self.assertEqual(session.writes,0)
        for options in ({'changed_before':True,'params':{'setting':'lighting_scheme','expected_value':0,'value':3}}, {'state':5}):
            record,session=await self.run_case(**options)
            self.assertTrue(record['failed']);self.assertFalse(session.login_attempted);self.assertEqual(session.writes,0)

    async def test_changed_configuration_after_login_is_not_overwritten(self):
        record,session=await self.run_case({'setting':'lighting_scheme','expected_value':0,'value':3},changed_after_login=True)
        self.assertTrue(record['failed']);self.assertTrue(session.login_attempted);self.assertTrue(session.logout_sent)
        self.assertEqual(session.writes,0);self.assertEqual(session.data['Headlights.GetAllSettings']['scheme'],1)

    async def test_rejected_pin_never_sends_a_setting(self):
        record,session=await self.run_case(reject_pin=True)
        self.assertTrue(record['failed']);self.assertEqual(record['auth']['login_result'],1)
        self.assertEqual(session.writes,0);self.assertTrue(session.logout_sent)

    async def test_unknown_ack_or_readback_is_preserved_without_retry(self):
        record,session=await self.run_case(lost_ack=True)
        self.assertEqual(session.writes,1);self.assertTrue(record['write_attempted'])
        self.assertEqual(record['write_error_type'],'TimeoutError');self.assertIsNone(record['setter_result'])
        self.assertFalse(record['after_snapshot']['queries'][-1]['values']['ecoModeEnabled']['value'])
        record,session=await self.run_case(readback_failure=True)
        self.assertEqual(session.writes,1);self.assertEqual(record['setter_result'],0)
        self.assertNotIn('after_snapshot',record);self.assertEqual(record['readback_error_type'],'TimeoutError')
        self.assertTrue(session.logout_sent)

    async def test_normal_configuration_mode_does_not_require_stopped(self):
        record,session=await self.run_case(state=6,require_stopped=False)
        self.assertEqual(session.writes,1);self.assertEqual(record['setter_result'],0)

    async def test_rejected_setting_keeps_the_reported_value_and_logs_out(self):
        record,session=await self.run_case(reject_setting=True)
        self.assertEqual(session.writes,1);self.assertEqual(record['setter_result'],1)
        self.assertTrue(record['after_snapshot']['queries'][-1]['values']['ecoModeEnabled']['value'])
        self.assertTrue(session.logout_sent)

    async def test_actual_capture_result_is_consumable_by_the_app_decoder(self):
        from app.server.operator_setting_commands import decode_change
        changes={'lighting_scheme':(0,3),'error_flashing':(True,False),'automatic_timer_enabled':(True,False),
            'automatic_timer_sensitivity':(2,0),'eco_mode':(True,False),'mower_house':(True,False)}
        for setting,(expected,value) in changes.items():
            nonce=str(uuid4());params={'setting':setting,'expected_value':expected,'value':value}
            record,_=await self.run_case(params,request_id=nonce)
            record.update(status='NATIVE_OPERATOR_EDIT_FINISHED',schema_sha256=edit.SCHEMA_SHA256,params=params,finished_at=edit.now())
            decoded=decode_change(record,{'mower':{'id':'fixture','serial_number':1}},nonce,params)
            self.assertEqual(decoded['command']['status'],'accepted',setting)
            self.assertTrue(decoded['command']['native_verification']['matches'],setting)
            self.assertTrue(decoded['command']['owner_auth']['logout_verified'],setting)
