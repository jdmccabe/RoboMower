"""Native operator edits keep credentials out of history and never resubmit."""
from copy import deepcopy
from datetime import datetime,timedelta,timezone
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
import json
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from .operator_setting_commands import contract,WRITE_SCHEMA_SHA256,decode_change,execute_change
from .native_setting_commands import NativeChangeUncertain
from .owner_pin import OwnerPinVault
from .main import create_app
from .service import CompanionService
from .store import Store
from .test_map_location_service import Client
from .test_map_locations import MID,SERIAL,VERSION
from .test_native_settings import capture

ROOT=Path(__file__).resolve().parents[2]


def worker_result(params,nonce,*,unknown=False,rejected_pin=False,malformed=False):
    start=datetime.now(timezone.utc)-timedelta(seconds=20);spec=contract()[params['setting']]
    samples=[capture(start+timedelta(seconds=offset)) for offset in (1,7,13)]
    for sample,value in zip(samples,(params['expected_value'],params['expected_value'],params['value'])):
        row=next(row for row in sample['queries'] if row['name']==spec['getter'])
        row['values'][spec['field']]['value']=value
        if spec['availability_field']:row['values'][spec['availability_field']]['value']=True
        sample.update(source_command_id=nonce,origin='explicit_operator_setting_edit')
    level=lambda value:{'result':0,'values':{'loginLevel':{'value':value}}}
    auth={'login_result':1 if rejected_pin else 0,'level_authenticated':level(0 if rejected_pin else 1),
        'logout':{'result':0,'values':{}},'level_after_logout':level(0)}
    return {'status':'NATIVE_OPERATOR_EDIT_FINISHED','schema_sha256':WRITE_SCHEMA_SHA256,
        'request_id':nonce,'params':params,'identity_verified':True,'identity':{'serial_number':SERIAL,'version':VERSION},
        'pin_submitted_once':True,'logout_sent_once':True,'auth':auth,'write_attempted':not rejected_pin,
        'setter_result':None if unknown or rejected_pin else 0,'initial_snapshot':samples[0],
        'before_snapshot':None if rejected_pin else samples[1],'after_snapshot':None if unknown or rejected_pin else samples[2],
        'captured_at':start.isoformat(),'write_prepared_at':(start+timedelta(seconds=12)).isoformat(),
        'finished_at':'bad timestamp' if malformed else (start+timedelta(seconds=20)).isoformat()}


class Bridge:
    busy=False
    unknown=False
    rejected_pin=False
    malformed=False
    def __init__(self):self.calls=[];self.reads=0
    def configured(self,snapshot):return True
    def change_operator_setting(self,snapshot,nonce,params,pin):
        self.calls.append((nonce,deepcopy(params),pin))
        return worker_result(params,nonce,unknown=self.unknown,rejected_pin=self.rejected_pin,malformed=self.malformed)
    def capture(self,snapshot):
        self.reads+=1;sample=capture(datetime.now(timezone.utc)-timedelta(seconds=5))
        params=self.calls[-1][1];spec=contract()[params['setting']]
        row=next(row for row in sample['queries'] if row['name']==spec['getter'])
        row['values'][spec['field']]['value']=params['value'];return sample


class OperatorSettingCommandTests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory(dir=ROOT/'app/private/test-workspaces');self.addCleanup(temp.cleanup);self.root=Path(temp.name)
        def protect(data,decrypt=False,*,purpose):return bytes(value^0xa5 for value in data)
        self.pin_vault=OwnerPinVault(self.root/'pins',protect=protect);self.bridge=Bridge()
        self.service=CompanionService(Store(self.root/'observations.sqlite3'),Client,settings_bridge=self.bridge,owner_pin_vault=self.pin_vault)
        self.addCleanup(self.service.close)
        self.browser=TestClient(create_app(self.service));self.browser.__enter__();self.addCleanup(self.browser.__exit__,None,None,None)
        self.browser.post('/api/connect',json={'key':'fixture','secret':'fixture'});self.service.vault.forget()
        self.path='/api/native-settings/operator-setting'
        self.body={'request_id':str(uuid4()),'expected_mower_id':MID,'setting':'eco_mode','expected_value':True,'value':False,'pin':'8642','remember_pin':True}

    def test_opt_in_pin_is_saved_after_verified_login_and_never_put_in_history(self):
        response=self.browser.post(self.path,json=self.body);self.assertEqual(response.status_code,200,response.text)
        data=response.json();command=data['commands'][0]
        self.assertEqual(command['kind'],'SetNativeOperatorSetting');self.assertEqual(command['status'],'accepted')
        self.assertTrue(command['native_verification']['matches']);self.assertTrue(data['native_owner_pin']['saved'])
        self.assertEqual(command['params'],{'setting':'eco_mode','expected_value':True,'value':False})
        self.assertEqual(self.pin_vault.load(self.service.snapshot),'8642')
        replay=self.browser.post(self.path,json={**self.body,'pin':'3579'})
        self.assertEqual(replay.status_code,200);self.assertEqual(len(self.bridge.calls),1)
        second={**self.body,'request_id':str(uuid4()),'pin':None,'remember_pin':False,'setting':'mower_house'}
        self.assertEqual(self.browser.post(self.path,json=second).status_code,200)
        self.assertEqual(self.bridge.calls[-1][2],'8642')
        forgotten=self.browser.post('/api/native-settings/operator-pin/forget',json={'expected_mower_id':MID})
        self.assertEqual(forgotten.status_code,200);self.assertFalse(forgotten.json()['native_owner_pin']['saved'])

    def test_unknown_outcome_is_not_retried_and_verification_is_public_read_only(self):
        self.bridge.unknown=True
        response=self.browser.post(self.path,json=self.body);self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json()['commands'][0]['status'],'uncertain')
        self.assertTrue(response.json()['commands'][0]['native_verification']['requires_read'])
        self.assertEqual(self.browser.post(self.path,json=self.body).status_code,200);self.assertEqual(len(self.bridge.calls),1)
        check=self.browser.post(self.path+'/'+self.body['request_id']+'/verify',json={'expected_mower_id':MID})
        self.assertEqual(check.status_code,200,check.text)
        self.assertEqual(check.json()['commands'][0]['status'],'uncertain');self.assertTrue(check.json()['commands'][0]['native_verification']['matches'])
        self.assertEqual((len(self.bridge.calls),self.bridge.reads),(1,1))
        self.assertEqual(self.browser.post('/api/commands/'+self.body['request_id']+'/verify',json={}).status_code,400)

    def test_all_six_fields_preserve_their_declared_scalar_types(self):
        values={'lighting_scheme':(1,0),'error_flashing':(True,False),'automatic_timer_enabled':(True,False),
            'automatic_timer_sensitivity':(2,0),'eco_mode':(True,False),'mower_house':(False,True)}
        for setting,(expected,value) in values.items():
            with self.subTest(setting=setting):
                body={**self.body,'request_id':str(uuid4()),'setting':setting,'expected_value':expected,'value':value,'remember_pin':False}
                response=self.browser.post(self.path,json=body);self.assertEqual(response.status_code,200,response.text)
                command=response.json()['commands'][0];self.assertEqual(command['status'],'accepted')
                self.assertIs(type(command['native_verification']['after_value']),type(value))
                self.assertTrue(command['native_verification']['matches'])
        self.assertFalse(self.pin_vault.status(self.service.snapshot)['saved'])

    def test_invalid_values_selection_and_duplicate_payload_stop_before_radio(self):
        for extra in ({'value':0},{'setting':'lighting_scheme','expected_value':0,'value':False},
                {'setting':'lighting_scheme','expected_value':0,'value':4},{'remember_pin':1},
                {'setting':'unknown'},{'extra':'unsupported'},{'expected_mower_id':'another'}):
            response=self.browser.post(self.path,json={**self.body,**extra})
            self.assertIn(response.status_code,(400,422));self.assertNotIn('8642',response.text)
        self.assertEqual(self.bridge.calls,[])
        missing=self.browser.post(self.path,json={**self.body,'pin':None})
        self.assertEqual(missing.status_code,200);self.assertEqual(missing.json()['commands'][0]['status'],'not_sent')
        self.assertEqual(self.bridge.calls,[])
        body={**self.body,'request_id':str(uuid4())}
        self.assertEqual(self.browser.post(self.path,json=body).status_code,200)
        self.assertEqual(self.browser.post(self.path,json={**body,'value':True}).status_code,400)
        self.assertEqual(len(self.bridge.calls),1)

    def test_rejected_saved_pin_is_removed_and_cannot_be_silently_reused(self):
        self.assertEqual(self.browser.post(self.path,json=self.body).status_code,200)
        self.bridge.rejected_pin=True
        body={**self.body,'request_id':str(uuid4()),'pin':None,'remember_pin':False}
        response=self.browser.post(self.path,json=body)
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json()['commands'][0]['status'],'not_sent')
        self.assertEqual(response.json()['commands'][0]['owner_auth']['status'],'rejected')
        self.assertFalse(response.json()['native_owner_pin']['saved'])
        third=self.browser.post(self.path,json={**body,'request_id':str(uuid4())})
        self.assertEqual(third.status_code,200);self.assertEqual(len(self.bridge.calls),2)

    def test_malformed_post_launch_result_stays_uncertain_and_does_not_save_pin(self):
        self.bridge.malformed=True
        response=self.browser.post(self.path,json=self.body);self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json()['commands'][0]['status'],'uncertain')
        self.assertFalse(response.json()['native_owner_pin']['saved'])
        self.assertEqual(self.browser.post(self.path,json=self.body).status_code,200);self.assertEqual(len(self.bridge.calls),1)

    def test_decoder_rejects_identity_auth_preflight_and_source_mismatches(self):
        params={key:self.body[key] for key in ('setting','expected_value','value')};nonce=self.body['request_id']
        for kind in ('serial','version','params','request','auth','time','origin'):
            raw=worker_result(params,nonce)
            if kind=='serial':raw['identity']['serial_number']+=1
            elif kind=='version':raw['identity']['version']='another'
            elif kind=='params':raw['params']={**params,'value':True}
            elif kind=='request':raw['request_id']=str(uuid4())
            elif kind=='auth':raw['auth']['level_authenticated']['values']['loginLevel']['value']=True
            elif kind=='time':raw['write_prepared_at']=raw['finished_at']
            else:raw['before_snapshot']['origin']='another'
            with self.assertRaises(ValueError,msg=kind):decode_change(raw,self.service.snapshot,nonce,params)

    def test_real_bridge_pipes_pin_and_rejects_bad_result_without_retry(self):
        root=self.root/'bridge';script=root/'firmware-research/change_operator_setting.py';script.parent.mkdir(parents=True)
        script.write_text('# fixture worker\n');session=script.with_name('owner_operator_session.py');session.write_text('# fixture session\n')
        bridge=SimpleNamespace(root=root,python=Path('fixture-python'),lock=threading.Lock(),configuration=lambda snapshot:(SERIAL,'01:02:03:04:05:06'))
        params={key:self.body[key] for key in ('setting','expected_value','value')};nonce=self.body['request_id']
        path=root/f'app/private/native-settings/operator-changes/change-{nonce}.json';path.parent.mkdir(parents=True)
        record=worker_result(params,nonce);record.update(reader_sha256=sha256(script.read_bytes()).hexdigest(),
            session_sha256=sha256(session.read_bytes()).hexdigest(),require_stopped=False)
        path.write_text(json.dumps(record))
        calls=[]
        def run(argv,**kwargs):
            calls.append(argv);self.assertNotIn('8642',' '.join(argv));self.assertEqual(json.loads(kwargs['input']),{'params':params,'pin':'8642'})
            return SimpleNamespace(returncode=0,stdout=json.dumps({'status':record['status'],'output':str(path.resolve())}))
        with patch('app.server.operator_setting_commands.subprocess.run',side_effect=run):
            self.assertEqual(execute_change(bridge,self.service.snapshot,nonce,params,'8642')['setter_result'],0)
        self.assertEqual(len(calls),1);self.assertFalse(bridge.lock.locked())
        record['finished_at']='bad timestamp';path.write_text(json.dumps(record))
        with patch('app.server.operator_setting_commands.subprocess.run',side_effect=run):
            with self.assertRaises(NativeChangeUncertain):execute_change(bridge,self.service.snapshot,nonce,params,'8642')
        self.assertEqual(len(calls),2);self.assertFalse(bridge.lock.locked())
