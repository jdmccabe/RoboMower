"""Public counter-reset contract; all writes use a synthetic transport."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from .commands import command_plan,verification
from .service import CompanionService,normalize
from .store import Store
from .test_commands import CommandClient

PARAMS={'expected_seconds':7200,'confirm_blades_changed':True}

class CounterClient(CommandClient):
    def __init__(self,*args):
        super().__init__(*args)
        a=self.resource['data']['attributes']
        a['statistics']={'cuttingBladeUsageTime':7200}
        a['metadata']['connected']=True
        a['mower'].update(state='PAUSED',activity='STOPPED_IN_GARDEN')

    def request(self,method,path,payload=None):
        result=super().request(method,path,payload)
        self.resource['data']['attributes']['statistics']['cuttingBladeUsageTime']=0
        return result

class BladeCounterTests(unittest.TestCase):
    def setUp(self):
        root=Path(__file__).resolve().parents[1]/'private/test-workspaces';root.mkdir(parents=True,exist_ok=True)
        self.temp=tempfile.TemporaryDirectory(dir=root);self.addCleanup(self.temp.cleanup)
        self.service=CompanionService(Store(Path(self.temp.name)/'data.sqlite3'),CounterClient)
        self.addCleanup(self.service.close);self.service.connect('fixture','fixture')

    def test_fixed_reset_plan_has_no_body_or_caller_supplied_route(self):
        plan=command_plan('ResetBladeCounter',PARAMS,normalize(self.service.client.resource))
        self.assertEqual(plan,{'method':'POST','path':'/mowers/real-mower/statistics/resetCuttingBladeUsageTime','body':None})
        with self.assertRaises(ValueError):command_plan('ResetBladeCounter',{**PARAMS,'url':'other'},normalize(self.service.client.resource))

    def test_missing_or_changed_counter_and_missing_confirmation_send_nothing(self):
        s=normalize(self.service.client.resource)
        for value in (None,0,8000,True,float('nan'),float('inf'),-1,1<<4000):
            s['statistics']['cuttingBladeUsageTime']=value
            with self.assertRaises(ValueError):command_plan('ResetBladeCounter',PARAMS,s)
        s['statistics']['cuttingBladeUsageTime']=7200
        for bad in ({'expected_seconds':7200},{**PARAMS,'confirm_blades_changed':False},{**PARAMS,'expected_seconds':True}):
            with self.assertRaises(ValueError):command_plan('ResetBladeCounter',bad,s)

    def test_running_or_offline_mower_cannot_reset_the_counter(self):
        s=normalize(self.service.client.resource)
        s['status'].update(state='IN_OPERATION',activity='MOWING')
        with self.assertRaises(ValueError):command_plan('ResetBladeCounter',PARAMS,s)
        s['status'].update(state='PAUSED',activity='STOPPED_IN_GARDEN');s['connected']=False
        with self.assertRaises(ValueError):command_plan('ResetBladeCounter',PARAMS,s)

    def test_accepted_reset_reads_back_zero_and_nonce_survives_restart(self):
        nonce='c3525a1d-c1aa-4c44-9eec-7f8c11000001'
        self.service.command(nonce,'ResetBladeCounter',PARAMS,'real-mower')
        result=self.service.view()['commands'][0]
        self.assertEqual(result['status'],'accepted');self.assertTrue(result['verification']['matches'])
        self.assertEqual(result['verification']['blade_usage_seconds'],0)
        self.service.command(nonce,'ResetBladeCounter',PARAMS,'real-mower')
        self.assertEqual(sum(c[0]=='POST' for c in self.service.client.calls if isinstance(c,tuple)),1)
        reopened=CompanionService(self.service.store,CounterClient);self.addCleanup(reopened.close);reopened.connect('fixture','fixture')
        reopened.command(nonce,'ResetBladeCounter',PARAMS,'real-mower')
        self.assertFalse(any(c[0]=='POST' for c in reopened.client.calls if isinstance(c,tuple)))

    def test_changed_preflight_and_uncertain_transport_are_never_retried(self):
        self.service.client.resource['data']['attributes']['statistics']['cuttingBladeUsageTime']=8000
        self.service.command('c3525a1d-c1aa-4c44-9eec-7f8c11000002','ResetBladeCounter',PARAMS,'real-mower')
        self.assertEqual(self.service.view()['commands'][0]['status'],'not_sent')
        self.service.client.resource['data']['attributes']['statistics']['cuttingBladeUsageTime']=7200
        self.service.client.fail_write=True;nonce='c3525a1d-c1aa-4c44-9eec-7f8c11000003'
        self.service.command(nonce,'ResetBladeCounter',PARAMS,'real-mower');self.service.command(nonce,'ResetBladeCounter',PARAMS,'real-mower')
        self.assertEqual(self.service.view()['commands'][0]['status'],'uncertain')
        self.assertEqual(sum(c[0]=='POST' for c in self.service.client.calls if isinstance(c,tuple)),1)

    def test_verification_needs_a_newer_valid_counter_report(self):
        before=normalize(self.service.client.resource);s=deepcopy(before)
        s['statistics']['cuttingBladeUsageTime']=0
        self.assertIsNone(verification('ResetBladeCounter',PARAMS,s,before)['matches'])
        s['source_timestamp']+=1
        self.assertTrue(verification('ResetBladeCounter',PARAMS,s,before)['matches'])
        s['statistics']['cuttingBladeUsageTime']=None
        self.assertIsNone(verification('ResetBladeCounter',PARAMS,s,before)['matches'])

if __name__=='__main__':unittest.main()
