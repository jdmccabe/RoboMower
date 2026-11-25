from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

from .calendar_data import normalize_tasks
from .commands import command_plan
from .details import fingerprint
from .service import CompanionService, normalize
from .store import Store
from .test_details import DetailClient, AREA


TASK={'start':1380,'duration':90,**{d: d=='monday' for d in ('monday','tuesday','wednesday','thursday','friday','saturday','sunday')},'workAreaId':7}


class EditorClient(DetailClient):
    def __init__(self,*args):
        super().__init__(*args);self.area=deepcopy(AREA)
        self.resource['data']['attributes']['settings']={'headlight':{'mode':'ALWAYS_OFF'}}

    def request(self,method,path,payload=None):
        if method=='GET' and path.endswith('/workAreas/7'):
            self.calls.append((method,path,payload));return 200,deepcopy(self.area)
        if method in ('POST','PATCH'):
            self.calls.append((method,path,payload));return 202,{}
        return super().request(method,path,payload)


class EditorTests(unittest.TestCase):
    def setUp(self):
        root=Path(__file__).resolve().parents[1]/'private/test-workspaces';root.mkdir(parents=True,exist_ok=True)
        self.temp=tempfile.TemporaryDirectory(dir=root);self.addCleanup(self.temp.cleanup)
        self.s=CompanionService(Store(Path(self.temp.name)/'observations.sqlite3'),EditorClient)
        self.addCleanup(self.s.close);self.s.connect('fixture-key','fixture-secret')

    def test_calendar_preserves_overnight_duration_and_scope(self):
        self.assertEqual(normalize_tasks([TASK],7),[TASK])
        self.assertEqual(normalize_tasks([{k:v for k,v in TASK.items() if k!='workAreaId'}],7),[TASK])
        for bad in ({**TASK,'duration':0},{**TASK,'monday':1},{**TASK,'workAreaId':8},{**TASK,'extra':True}):
            with self.assertRaises(ValueError): normalize_tasks([bad],7)
        detail={'tasks':[],'area_id':7,'clock':'mower_local'}
        params={'tasks':[TASK],'area_id':7,'expected_fingerprint':fingerprint(detail)}
        plan=command_plan('SetCalendar',params,normalize(self.s.client.resource),detail)
        self.assertTrue(plan['path'].endswith('/workAreas/7/calendar'))
        self.assertEqual(plan['body']['data']['attributes']['tasks'],[TASK])
        with self.assertRaises(ValueError): command_plan('SetCalendar',{**params,'area_id':None},normalize(self.s.client.resource),detail)

    def test_calendar_conflict_is_not_sent_and_other_area_is_never_replaced(self):
        original=self.s.details('calendar',7,download=True)
        self.s.client.area['data']['attributes']['calendar']['tasks']=[TASK]
        self.s.command('e9eaf0a0-1000-4000-8000-000000000001','SetCalendar',
                       {'tasks':[],'area_id':7,'expected_fingerprint':original['fingerprint']})
        self.assertEqual(self.s.view()['commands'][0]['status'],'not_sent')
        self.assertFalse(any(c[0]=='POST' for c in self.s.client.calls if isinstance(c,tuple)))

    def test_calendar_submission_replaces_only_the_chosen_area(self):
        original=self.s.details('calendar',7,download=True)
        self.s.command('e9eaf0a0-1000-4000-8000-000000000002','SetCalendar',
                       {'tasks':[TASK],'area_id':7,'expected_fingerprint':original['fingerprint']})
        writes=[c for c in self.s.client.calls if isinstance(c,tuple) and c[0]=='POST']
        self.assertEqual(len(writes),1)
        self.assertEqual(writes[0][1],'/mowers/real-mower/workAreas/7/calendar')
        self.assertEqual(writes[0][2]['data']['attributes']['tasks'],[TASK])
        self.assertEqual(self.s.view()['commands'][0]['status'],'accepted')

    def test_partial_area_update_checks_only_the_changed_fields(self):
        snapshot=normalize(self.s.client.resource);area=self.s.client.area['data']['attributes']
        params={'area_id':7,'changes':{'cuttingHeight':60,'enable':False},'expected':{'cuttingHeight':50,'enable':True}}
        plan=command_plan('SetArea',params,snapshot,area)
        self.assertEqual(plan['body']['data']['attributes'],{'cuttingHeight':60,'enable':False})
        self.assertEqual(plan['method'],'PATCH')
        for bad in ({**params,'changes':{'overlap':50}}, {**params,'changes':{'type':'RANDOM'}}, {**params,'expected':{'cuttingHeight':40,'enable':True}}):
            with self.assertRaises(ValueError): command_plan('SetArea',bad,snapshot,area)

    def test_headlights_and_height_use_supported_model_specific_routes(self):
        snapshot=normalize(self.s.client.resource);snapshot['capabilities']['headlights']=True
        plan=command_plan('SetHeadlight',{'mode':'EVENING_ONLY','expected_mode':'ALWAYS_OFF'},snapshot)
        self.assertEqual(plan['body']['data']['attributes'],{'headlight':{'mode':'EVENING_ONLY'}})
        with self.assertRaises(ValueError): command_plan('SetHeadlight',{'mode':'ALWAYS_ON','expected_mode':'ALWAYS_ON'},snapshot)
        with self.assertRaises(ValueError): command_plan('SetGlobalHeight',{'height':6,'expected_height':5},snapshot)
        snapshot['capabilities']['workAreas']=False;snapshot['settings']['cuttingHeight']=5
        self.assertEqual(command_plan('SetGlobalHeight',{'height':6,'expected_height':5},snapshot)['body']['data']['attributes'],{'cuttingHeight':6})


if __name__=='__main__': unittest.main()
