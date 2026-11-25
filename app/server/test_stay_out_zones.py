"""Official cloud zone PATCH contract, fresh-state gates and no uncertain replay."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

from .commands import command_plan, validate_command
from .service import CompanionService, normalize, ApiError
from .store import Store
from .test_commands import CommandClient

ZONE='00000000-1111-4222-8333-000000000001'
PARAMS={'zone_id':ZONE,'enabled':False,'expected_enabled':True,'expected_name':'Tree'}


class ZoneClient(CommandClient):
    def __init__(self,*args):
        super().__init__(*args)
        self.resource['data']['attributes']['capabilities']['stayOutZones']=True
        self.zones={'dirty':False,'zones':[{'id':ZONE,'name':'Tree','enabled':True}]}
        self.uncertain=False

    def request(self,method,path,payload=None):
        self.calls.append((method,path,payload))
        if method=='GET' and path.endswith('/stayOutZones'):
            return 200,{'data':{'type':'stayOutZones','attributes':deepcopy(self.zones)}}
        if method=='PATCH' and path.endswith('/stayOutZones/'+ZONE):
            if self.uncertain:
                raise ApiError('Synthetic uncertain zone reply')
            self.zones['zones'][0]['enabled']=payload['data']['attributes']['enable']
            return 202,{}
        raise AssertionError('Unexpected synthetic API operation')


class ZoneTests(unittest.TestCase):
    def setUp(self):
        root=Path(__file__).resolve().parents[1]/'private/test-workspaces'
        root.mkdir(parents=True,exist_ok=True)
        self.temp=tempfile.TemporaryDirectory(dir=root);self.addCleanup(self.temp.cleanup)
        self.s=CompanionService(Store(Path(self.temp.name)/'observations.sqlite3'),ZoneClient)
        self.addCleanup(self.s.close);self.s.connect('fixture-key','fixture-secret')

    def test_typed_official_patch_and_fresh_readback_are_verified_and_cached(self):
        nonce='2be3082b-0d6c-4ef4-ae41-c328f949e101'
        result=self.s.command(nonce,'SetStayOutZone',PARAMS,'real-mower')
        cmd=result['commands'][0]
        self.assertEqual(cmd['status'],'accepted');self.assertTrue(cmd['verification']['matches'])
        self.assertIs(cmd['verification']['zone_enabled'],False)
        writes=[c for c in self.s.client.calls if c[0]=='PATCH']
        self.assertEqual(writes,[('PATCH','/mowers/real-mower/stayOutZones/'+ZONE,
            {'data':{'type':'stayOutZone','id':ZONE,'attributes':{'enable':False}}})])
        self.assertIs(self.s.details('zones')['data']['zones'][0]['enabled'],False)

    def test_unsynchronized_duplicate_renamed_missing_or_changed_zone_never_writes(self):
        for i,mutate in enumerate((lambda z:z.update(dirty=True),lambda z:z.update(available=False),lambda z:z['zones'].append(deepcopy(z['zones'][0])),
            lambda z:z['zones'][0].update(name='Changed'),lambda z:z['zones'].clear(),
            lambda z:z['zones'][0].update(enabled=False))):
            self.s.client.zones={'dirty':False,'zones':[{'id':ZONE,'name':'Tree','enabled':True}]}
            mutate(self.s.client.zones)
            result=self.s.command(f'2be3082b-0d6c-4ef4-ae41-c328f949e2{i:02d}','SetStayOutZone',PARAMS)
            self.assertEqual(result['commands'][0]['status'],'not_sent')
        self.assertFalse(any(c[0]=='PATCH' for c in self.s.client.calls))

    def test_capability_installation_identity_and_boolean_validation_block_write(self):
        snapshot=normalize(self.s.client.resource);detail=self.s.client.zones
        for values in ({**PARAMS,'zone_id':'../../other'}, {**PARAMS,'enabled':1},
                       {**PARAMS,'expected_enabled':None}, {**PARAMS,'extra':True}):
            with self.assertRaises(ValueError):validate_command('SetStayOutZone',values)
        snapshot['capabilities']['stayOutZones']=False
        with self.assertRaises(ValueError):command_plan('SetStayOutZone',PARAMS,snapshot,detail)
        snapshot['capabilities']['stayOutZones']=True
        with self.assertRaises(ValueError):command_plan('SetStayOutZone',
            {**PARAMS,'expected_installation_revision':'a'*64},snapshot,detail,'b'*64)
        with self.assertRaises(ValueError):self.s.command('2be3082b-0d6c-4ef4-ae41-c328f949e301','SetStayOutZone',PARAMS,'other-mower')
        self.assertFalse(any(c[0]=='PATCH' for c in self.s.client.calls))

    def test_uncertain_zone_change_is_retained_without_replay(self):
        self.s.client.uncertain=True;nonce='2be3082b-0d6c-4ef4-ae41-c328f949e401'
        result=self.s.command(nonce,'SetStayOutZone',PARAMS)
        self.assertEqual(result['commands'][0]['status'],'uncertain')
        self.s.command(nonce,'SetStayOutZone',PARAMS)
        self.assertEqual(sum(c[0]=='PATCH' for c in self.s.client.calls),1)


if __name__=='__main__':unittest.main()
