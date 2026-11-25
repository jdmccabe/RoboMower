from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

from .details import decode_detail, read_detail, fingerprint
from .service import CompanionService, ApiError
from .store import Store
from .test_commands import CommandClient


AREA={'data':{'type':'workArea','id':7,'attributes':{'workAreaId':7,'name':'Fixture lawn','enabled':True,'type':'SYSTEMATIC',
      'cuttingHeight':50,'orientation':900,'orientationShift':900,'calendar':{'tasks':[]}}}}
MESSAGES={'data':{'type':'messages','attributes':{'messages':[{'time':1234567890000,'code':25,'severity':'ERROR'}]}}}


class DetailClient(CommandClient):
    def request(self, method, path, payload=None):
        self.calls.append((method,path,payload))
        if method != 'GET': raise AssertionError('Read-only fixture attempted a write')
        if self.fail: raise ApiError('Synthetic detail failure')
        if path.endswith('/messages'): return 200,deepcopy(MESSAGES)
        if path.endswith('/workAreas/7'): return 200,deepcopy(AREA)
        if path.endswith('/profiles'): return 200,{'data':[{'type':'profile','id':1,'attributes':{'name':'Fixture','active':True}}]}
        if path.endswith('/stayOutZones'): return 200,{'data':{'attributes':{'dirty':False,'zones':[]}}}
        raise AssertionError('Unexpected fixed detail route')


class DetailTests(unittest.TestCase):
    def setUp(self):
        root=Path(__file__).resolve().parents[1]/'private/test-workspaces';root.mkdir(parents=True,exist_ok=True)
        self.temp=tempfile.TemporaryDirectory(dir=root);self.addCleanup(self.temp.cleanup)
        self.service=CompanionService(Store(Path(self.temp.name)/'observations.sqlite3'),DetailClient)
        self.addCleanup(self.service.close);self.service.connect('fixture-key','fixture-secret')

    def test_vendor_envelopes_and_empty_known_lists(self):
        self.assertEqual(decode_detail('messages',MESSAGES)['messages'][0]['code'],25)
        area=decode_detail('work-area',AREA,7)
        self.assertEqual(area['calendar']['tasks'],[])
        self.assertEqual(read_detail(self.service.client,'real-mower','profiles')['profiles'][0]['id'],1)
        zones=read_detail(self.service.client,'real-mower','zones')
        self.assertIs(zones['dirty'],False)
        self.assertEqual(zones['zones'],[])
        missing=decode_detail('zones',{'data':{'attributes':{}}})
        self.assertIs(missing['available'],False)
        self.assertIsNone(missing['zones'])
        self.assertEqual(fingerprint({'x':1,'y':2}),fingerprint({'y':2,'x':1}))

    def test_malformed_unknown_and_wrong_area_are_rejected(self):
        for kind,raw,key in [('messages',{'data':{'attributes':{}}},None),('work-area',AREA,8),('profiles',{'data':{}},None)]:
            with self.assertRaises(ApiError): decode_detail(kind,raw,key)
        for kind,key in [('firmware',None),('work-area',-1),('messages',7)]:
            with self.assertRaises(ValueError): read_detail(self.service.client,'real-mower',kind,key)
        self.assertFalse(any(c[0] in ('POST','PATCH','DELETE') for c in self.service.client.calls if isinstance(c,tuple)))

    def test_cache_persists_last_good_and_selected_account_separation(self):
        self.assertEqual(self.service.details('messages')['status'],'not_downloaded')
        loaded=self.service.details('messages',download=True)
        self.assertEqual(loaded['data']['messages'][0]['code'],25)
        calls=len(self.service.client.calls)
        self.assertEqual(self.service.details('messages'),loaded)
        self.assertEqual(len(self.service.client.calls),calls)
        self.service.client.fail=True
        with self.assertRaises(ApiError): self.service.details('messages',download=True)
        self.assertEqual(self.service.details('messages'),loaded)
        self.assertIsNone(self.service.store.detail('another-mower','messages',''))
        self.service.demo()
        self.assertEqual(self.service.details('messages')['status'],'not_connected')


if __name__=='__main__': unittest.main()
