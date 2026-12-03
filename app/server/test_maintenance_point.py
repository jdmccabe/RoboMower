"""Maintenance cloud command contracts; fake account/transport,never a mower."""
from copy import deepcopy
from datetime import datetime,timedelta,timezone
from pathlib import Path
import tempfile,unittest,uuid
from unittest.mock import patch
from . import maintenance_point as m
from .commands import command_plan,validate_command,verification
from .service import CompanionService,normalize
from .store import Store
from .service_imports import ApiError
from .test_commands import CommandClient

SERIAL=123456789

def resource():
    return {'id':'fixture-device','mowerSerialId':str(SERIAL),'valueFound':True,
        'capabilities':{'epos':True,'sites':True},'status':{'valueFound':True,'connected':True,
        'startupSequenceRequired':False,'lastErrorCode':0,'mowerStatus':{'state':'IN_OPERATION'}}}

def report(seconds,mode='POI',activity='GOING_HOME',state='IN_OPERATION'):
    at=datetime(2026,12,2,tzinfo=timezone.utc)+timedelta(seconds=seconds)
    return {'observed_at':at.isoformat(),'source_timestamp':int(at.timestamp()*1000),'connected':True,
        'status':{'mode':mode,'activity':activity,'state':state,'error_code':0,'inactive_reason':'NONE'}}

class BackendClient(CommandClient):
    def __init__(self,*args):
        super().__init__(*args);self.key='fixture-key';self.token='fixture-token';self.last_request=0
        self.resource['data']['attributes']['system']['serialNumber']=SERIAL
        self.resource['data']['attributes']['metadata'].update(connected=True,statusTimestamp=int(datetime.now(timezone.utc).timestamp()*1000)-5000)
        self.rows=[resource()];self.backend_posts=[];self.backend_error=None;self.read_error=None
    def login(self):pass
    def send(self,method,url,headers,body):
        assert url.startswith(m.BASE);self.calls.append(('backend',method,url))
        if method=='GET':
            if self.read_error:raise self.read_error
            return 200,deepcopy(self.rows)
        self.backend_posts.append((method,url,headers,body))
        if self.backend_error:raise self.backend_error
        attrs=self.resource['data']['attributes'];attrs['mower'].update(mode='POI',state='IN_OPERATION',activity='GOING_HOME',errorCode=0)
        attrs['metadata']['statusTimestamp']=int(datetime.now(timezone.utc).timestamp()*1000)+200
        return 200,{'accepted':True}

class PlanTests(unittest.TestCase):
    def snapshot(self):return normalize(BackendClient().resource)
    def test_exact_normal_backend_route_and_empty_body(self):
        plan=command_plan(m.KIND,{},self.snapshot(),resource())
        self.assertEqual(plan,{'transport':'maintenance-point','method':'POST','path':'/app/v1/mowers/fixture-device/control/park/poi','body':None})
        self.assertNotIn('/actions',plan['path'])
    def test_no_arbitrary_params_or_destinations(self):
        for params in [{'url':'https://example.test'},{'pin':'0000'},{'point_id':3}]:
            with self.assertRaises(ValueError):validate_command(m.KIND,params)
        for value in ['../other','https://example.test','x?other=1','x/a']:
            row=resource();row['id']=value
            with self.assertRaises(ValueError):command_plan(m.KIND,{},self.snapshot(),row)
    def test_serial_and_normal_readiness_are_required(self):
        for mode in ['serial','ambiguous_type','unsupported','offline','startup','fault','unknown_state','unknown_value']:
            row=resource()
            if mode=='serial':row['mowerSerialId']='999'
            elif mode=='ambiguous_type':row['mowerSerialId']=SERIAL
            elif mode=='unsupported':row['capabilities']['epos']=False
            elif mode=='offline':row['status']['connected']=False
            elif mode=='startup':row['status']['startupSequenceRequired']=True
            elif mode=='fault':row['status']['lastErrorCode']=25
            elif mode=='unknown_state':row['status']['mowerStatus']={}
            else:row['valueFound']=False
            with self.subTest(mode=mode),self.assertRaises(ValueError):m.command_plan(self.snapshot(),row)
    def test_request_surface_cannot_forward_tokens_to_another_endpoint(self):
        c=BackendClient()
        for method,path in [('POST','/app/v1/mowers/fixture-device/control/start'),('GET','https://example.test'),('DELETE',m.LIST)]:
            with self.assertRaises(ValueError):m.request(c,method,path)
        self.assertFalse(c.calls)

class VerificationTests(unittest.TestCase):
    def setUp(self):self.before=report(50,'HOME','PARKED_IN_CS')
    def test_charger_is_not_the_maintenance_destination(self):
        v=verification(m.KIND,{},report(54,'HOME','PARKED_IN_CS'),self.before)
        self.assertEqual(v['maintenance']['phase'],'at_charger');self.assertIsNone(v['matches']);self.assertNotIn('park',v)
    def test_travel_then_reported_park_keeps_physical_limit(self):
        v=m.verification(report(54),self.before)
        self.assertEqual(v['maintenance']['phase'],'travelling');self.assertIsNone(v['matches'])
        done=m.verification(report(55,activity='STOPPED_IN_GARDEN',state='RESTRICTED'),self.before,v)
        self.assertEqual(done['maintenance']['phase'],'parked_reported');self.assertTrue(done['matches'])
        self.assertIn('do not independently verify',done['note'])
    def test_manual_stop_and_fault_cannot_be_reported_as_arrival(self):
        for state in ['STOPPED','PAUSED','ERROR','FATAL_ERROR']:
            v=m.verification(report(54,activity='STOPPED_IN_GARDEN',state=state),self.before)
            self.assertFalse(v['matches']);self.assertIn(v['maintenance']['phase'],['fault','manual_action'])
    def test_stale_offline_and_future_reports_preserve_last_progress(self):
        good=m.verification(report(54),self.before)
        for row in [report(54),{**report(55),'connected':False},{**report(55),'source_timestamp':56001}]:
            v=m.verification(row,self.before,good)
            self.assertIsNone(v['matches']);self.assertFalse(v['newer_source_status'])
            self.assertEqual(v['maintenance']['last_evidence'],good['maintenance']['last_evidence'])
    def test_satellite_wait_and_wrong_mowing_mode_are_not_arrival(self):
        row=report(54);row['status']['inactive_reason']='SEARCHING_FOR_SATELLITES'
        self.assertEqual(m.verification(row,self.before)['maintenance']['phase'],'satellite_search')
        self.assertEqual(m.verification(report(54,'MAIN_AREA','MOWING'),self.before)['maintenance']['phase'],'awaiting')

class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.service=CompanionService(Store(Path(self.temp.name)/'observations.sqlite3'),BackendClient)
        self.addCleanup(self.service.close);self.service.connect('fixture-key','fixture-secret')
        self.sleep=patch('app.server.maintenance_point.time.sleep');self.sleep.start();self.addCleanup(self.sleep.stop)
    def send(self,nonce=None):
        self.service.command(nonce or str(uuid.uuid4()),m.KIND,{},expected_mower_id='real-mower')
        return self.service.view()['commands'][0]
    def test_one_normal_post_then_read_only_verification_and_duplicate_safe(self):
        nonce=str(uuid.uuid4());row=self.send(nonce);c=self.service.client
        self.assertEqual(row['status'],'accepted');self.assertEqual(row['verification']['maintenance']['phase'],'travelling')
        self.assertEqual(len(c.backend_posts),1);method,url,headers,body=c.backend_posts[0]
        self.assertEqual(url,m.BASE+'/app/v1/mowers/fixture-device/control/park/poi');self.assertEqual(body,b'')
        self.assertEqual(headers['Authorization'],'Bearer fixture-token');self.assertEqual(headers['X-Api-Key'],'fixture-key')
        self.send(nonce);self.service.verify_command(nonce);self.assertEqual(len(c.backend_posts),1)
        self.assertNotIn('fixture-token',self.service.store.path.read_bytes().decode('latin1'))
    def test_wrong_or_duplicate_serial_sends_no_post(self):
        c=self.service.client
        for rows in [[],[resource(),resource()],[{**resource(),'mowerSerialId':'999'}]]:
            c.rows=rows;self.assertEqual(self.send()['status'],'not_sent')
        self.assertEqual(c.backend_posts,[])
    def test_rejected_and_uncertain_commands_are_never_automatically_retried(self):
        for error,status in [(ApiError('rejected',http_status=403),'rejected'),(ApiError('lost connection'),'uncertain')]:
            c=self.service.client;c.backend_error=error;nonce=str(uuid.uuid4());before=len(c.backend_posts)
            self.assertEqual(self.send(nonce)['status'],status);self.send(nonce)
            self.service.verify_command(nonce);self.assertEqual(len(c.backend_posts),before+1)
    def test_failed_account_lookup_and_unsafe_startup_stop_before_submission(self):
        c=self.service.client;c.read_error=ApiError('forbidden',http_status=403)
        self.assertEqual(self.send()['status'],'not_sent');c.read_error=None;c.rows[0]['status']['startupSequenceRequired']=True
        self.assertEqual(self.send()['status'],'not_sent');self.assertEqual(c.backend_posts,[])
    def test_refresh_updates_progress_without_another_command(self):
        nonce=str(uuid.uuid4());self.send(nonce);c=self.service.client
        c.resource['data']['attributes']['mower'].update(state='RESTRICTED',activity='STOPPED_IN_GARDEN',mode='POI')
        c.resource['data']['attributes']['metadata']['statusTimestamp']=int(datetime.now(timezone.utc).timestamp()*1000)+400
        row=self.service.refresh()['commands'][0]
        self.assertEqual(row['verification']['maintenance']['phase'],'parked_reported');self.assertEqual(len(c.backend_posts),1)
    def test_persistent_request_claim_prevents_resubmission_after_service_restart(self):
        nonce=str(uuid.uuid4());self.send(nonce)
        other=CompanionService(self.service.store,BackendClient);self.addCleanup(other.close);other.connect('fixture-key','fixture-secret')
        other.command(nonce,m.KIND,{},expected_mower_id='real-mower');self.assertFalse(other.client.backend_posts)

if __name__=='__main__':unittest.main(verbosity=2)
