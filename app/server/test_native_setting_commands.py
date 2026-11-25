"""Native changes are typed, device-bound, idempotent and independently checked."""
from copy import deepcopy
from datetime import datetime,timedelta,timezone
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
import unittest

from fastapi.testclient import TestClient
from .native_setting_commands import decode_change,NativeChangeUncertain,WRITE_SCHEMA_SHA256
from .main import create_app
from .service import CompanionService
from .store import Store
from .test_map_location_service import Client
from .test_map_locations import MID,SERIAL,VERSION,snapshot
from .test_native_settings import capture

ROOT=Path(__file__).resolve().parents[2]


def result(params,nonce,*,uncertain=False,at=None):
    at=at or datetime.now(timezone.utc)
    before=capture(at);after=None if uncertain else capture(at+timedelta(seconds=6))
    before['queries'][2]['values']['sensitivity']['value']=params['expected_value']
    before['queries'][2]['values']['enabled']['value']=params['expected_enabled']
    if after:after['queries'][2]['values']['sensitivity']['value']=params['value']
    for sample in (before,after):
        if sample:sample.update(source_command_id=nonce,origin='explicit_sensitivity_edit')
    return {'status':'NATIVE_SPOT_CHANGE_FINISHED','schema_sha256':WRITE_SCHEMA_SHA256,
        'reader_sha256':sha256((ROOT/'firmware-research/change_spot_sensitivity.py').read_bytes()).hexdigest(),
        'request_id':nonce,'params':params,'identity_verified':True,'identity':{'serial_number':SERIAL,'version':VERSION},
        'write_attempted':True,'setter_result':None if uncertain else 0,'before_snapshot':before,'after_snapshot':after,
        'write_prepared_at':(at+timedelta(seconds=5)).isoformat(),'captured_at':at.isoformat(),
        'finished_at':(at+timedelta(seconds=12)).isoformat(),'require_dormant':False}


class Bridge:
    busy=False
    calls=0
    reads=0
    uncertain=False
    malformed=False
    def configured(self,snapshot):return True
    def change_sensitivity(self,snapshot,nonce,params):
        self.calls+=1
        record=result(params,nonce,uncertain=self.uncertain)
        if self.malformed:record['finished_at']='bad timestamp'
        return record
    def capture(self,snapshot):
        self.reads+=1
        record=capture(datetime.now(timezone.utc))
        record['queries'][2]['values']['sensitivity']['value']=3
        return record


class NativeSettingCommandTests(unittest.TestCase):
    def setUp(self):
        directory=ROOT/'app/private/test-workspaces'
        temp=TemporaryDirectory(dir=directory);self.addCleanup(temp.cleanup);self.root=Path(temp.name)
        self.bridge=Bridge();self.service=CompanionService(Store(self.root/'observations.sqlite3'),Client,settings_bridge=self.bridge)
        self.addCleanup(self.service.close)
        self.browser=TestClient(create_app(self.service));self.browser.__enter__();self.addCleanup(self.browser.__exit__,None,None,None)
        self.browser.post('/api/connect',json={'key':'fixture','secret':'fixture'});self.service.vault.forget()
        self.body={'request_id':str(uuid4()),'expected_mower_id':MID,'expected_value':2,'expected_enabled':False,'value':3}
        self.path='/api/native-settings/spot-sensitivity'

    def test_zero_is_a_value_and_repeated_id_never_submits_again(self):
        body={**self.body,'value':0}
        first=self.browser.post(self.path,json=body)
        self.assertEqual(first.status_code,200,first.text)
        command=first.json()['commands'][0]
        self.assertEqual(command['kind'],'SetNativeSpotSensitivity')
        self.assertEqual(command['status'],'accepted')
        self.assertTrue(command['native_verification']['matches'])
        self.assertEqual(command['native_verification']['after_value'],0)
        self.assertEqual(first.json()['native_settings_update']['report']['groups'][2]['settings'][1]['value'],0)
        self.assertEqual(self.browser.post(self.path,json=body).status_code,200)
        self.assertEqual(self.bridge.calls,1)
        self.assertEqual(self.browser.post(self.path,json={**body,'value':4}).status_code,400)
        self.assertEqual(self.bridge.calls,1)

    def test_input_and_account_mismatches_stop_before_the_bridge(self):
        for extra in ({'value':False},{'value':'0'},{'value':5},{'expected_enabled':0},{'pin':'1234'}):
            self.assertEqual(self.browser.post(self.path,json={**self.body,**extra}).status_code,422)
        self.assertEqual(self.browser.post(self.path,json={**self.body,'expected_mower_id':'other'}).status_code,400)
        self.assertEqual(self.bridge.calls,0)

    def test_unknown_outcome_is_not_retried_and_check_is_read_only(self):
        self.bridge.uncertain=True
        first=self.browser.post(self.path,json=self.body)
        command=first.json()['commands'][0]
        self.assertEqual(command['status'],'uncertain')
        self.assertTrue(command['native_verification']['requires_read'])
        self.assertEqual(self.browser.post(self.path,json=self.body).status_code,200)
        self.assertEqual(self.bridge.calls,1)
        check=self.browser.post(self.path+'/'+self.body['request_id']+'/verify',json={'expected_mower_id':MID})
        self.assertEqual(check.status_code,200,check.text)
        self.assertTrue(check.json()['commands'][0]['native_verification']['matches'])
        self.assertEqual(check.json()['commands'][0]['status'],'uncertain')
        self.assertEqual((self.bridge.calls,self.bridge.reads),(1,1))
        self.assertEqual(self.browser.post('/api/commands/'+self.body['request_id']+'/verify',json={}).status_code,400)
        self.assertEqual(self.bridge.reads,1)

    def test_malformed_worker_result_is_uncertain_after_a_possible_submission(self):
        self.bridge.malformed=True
        response=self.browser.post(self.path,json=self.body)
        self.assertEqual(response.status_code,200,response.text)
        command=response.json()['commands'][0]
        self.assertEqual(command['status'],'uncertain')
        self.assertTrue(command['native_verification']['requires_read'])
        self.assertEqual(self.browser.post(self.path,json=self.body).status_code,200)
        self.assertEqual(self.bridge.calls,1)

    def test_rejected_ack_and_changed_preflight_do_not_become_verified_writes(self):
        params={key:self.body[key] for key in ('expected_value','expected_enabled','value')};nonce=self.body['request_id']
        raw=result(params,nonce)
        raw['setter_result']=1
        raw['after_snapshot']['queries'][2]['values']['sensitivity']['value']=2
        decoded=decode_change(raw,snapshot(),nonce,params)
        self.assertEqual(decoded['command']['status'],'rejected')
        self.assertFalse(decoded['command']['native_verification']['matches'])
        raw['write_attempted']=False;raw['setter_result']=None;raw['after_snapshot']=None
        raw['before_snapshot']['queries'][2]['values']['sensitivity']['value']=1
        decoded=decode_change(raw,snapshot(),nonce,params)
        self.assertEqual(decoded['command']['status'],'not_sent')
        self.assertFalse(decoded['command']['native_verification']['requires_read'])
        for kind in ('serial','version','params','request','schema'):
            changed=deepcopy(result(params,nonce))
            if kind=='serial':changed['identity']['serial_number']+=1
            elif kind=='version':changed['identity']['version']='other'
            elif kind=='params':changed['params']={**params,'value':4}
            elif kind=='request':changed['request_id']=str(uuid4())
            else:changed['schema_sha256']='0'*64
            with self.assertRaises(ValueError):decode_change(changed,snapshot(),nonce,params)
