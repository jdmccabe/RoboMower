"""Reviewed cloud profile activation and map cache behavior with a fixture account."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from .mowing_profiles import review_profiles
from .service import ApiError, CompanionService
from .site_map import MapError
from .store import Store
from .test_editors import EditorClient
from .test_site_map import SVG


HOME='101'
SECOND='9223372036854775807'
MOWER='real-mower'
REQUEST='46719dca-43ac-4652-a0bc-2b4a35bd9a72'
PATH=f'/mowers/{MOWER}/profiles'


class ProfileClient(EditorClient):
    def __init__(self,*args):
        super().__init__(*args)
        self.resource['data']['attributes']['metadata']['connected']=True
        self.active=HOME
        self.names={HOME:'Home',SECOND:'Orchard'}
        self.fail_activation=False

    def resource_for(self,key):
        return {'id':key if key==HOME else int(key),'type':'profile',
                'attributes':{'name':self.names[key],'active':key==self.active}}

    def request(self,method,path,payload=None):
        if not path.startswith(PATH):
            return super().request(method,path,payload)
        self.calls.append((method,path,payload))
        if method=='GET' and path==PATH:
            return 200,{'data':[self.resource_for(key) for key in reversed(self.names)]}
        if method=='GET' and path==PATH+'/current':
            return 200,{'data':self.resource_for(self.active) if self.active else None}
        if method=='POST' and path==PATH+'/'+SECOND:
            if self.fail_activation: raise ApiError('Synthetic uncertain transport failure')
            return 200,{}
        raise AssertionError(f'Unexpected profile request {method} {path}')


class MowingProfileTests(unittest.TestCase):
    def setUp(self):
        root=Path(__file__).resolve().parents[1]/'private/test-workspaces'
        root.mkdir(parents=True,exist_ok=True)
        temp=TemporaryDirectory(dir=root)
        self.addCleanup(temp.cleanup)
        self.service=CompanionService(Store(Path(temp.name)/'profiles.sqlite3'),ProfileClient,map_fetcher=lambda *_:SVG)
        self.addCleanup(self.service.close)
        self.service.connect('fixture-key','fixture-secret')

    def review(self):
        return self.service.details('profiles',download=True)['data']['review']

    def activate(self,review,request=REQUEST,profile=SECOND):
        return self.service.command(request,'ActivateProfile',{'profile_id':profile,
          'expected_profile_revision':review['revision']},MOWER)['commands'][0]

    def writes(self):
        return [call for call in self.service.client.calls if isinstance(call,tuple) and call[0]!='GET' and call[0]!='read']

    def test_canonical_ids_and_stable_list_fingerprint(self):
        rows=[{'id':HOME,'name':'Home','active':True},{'id':int(SECOND),'name':'Orchard','active':False}]
        revision=review_profiles({'profiles':rows})
        self.assertEqual(revision['current_profile_id'],HOME)
        self.assertEqual([item['profile_id'] for item in revision['profiles']],[HOME,SECOND])
        self.assertEqual(review_profiles({'profiles':list(reversed(rows))}),revision)
        self.assertIsNone(review_profiles({'profiles':[]})['current_profile_id'])
        for bad in ('01',0,True,'9223372036854775808','1/activate'):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                review_profiles({'profiles':[{'id':bad,'name':'Invalid','active':True}]})
        with self.assertRaises(ValueError):
            review_profiles({'profiles':[rows[0],{**rows[0],'id':int(HOME)}]})

    def test_cached_legacy_profile_list_can_be_reviewed_without_a_new_cloud_read(self):
        legacy={'status':'ready','mower_id':MOWER,'observed_at':'2026-11-02T10:00:00Z','fingerprint':'legacy',
                'data':{'profiles':[{'id':HOME,'name':'Home','active':True}]}}
        self.service.store.save_detail(MOWER,'profiles','',legacy)
        calls=list(self.service.client.calls)
        result=self.service.details('profiles')
        self.assertEqual(result['data']['review']['current_profile_id'],HOME)
        self.assertEqual(result['data']['profiles'],legacy['data']['profiles'])
        self.assertEqual(self.service.client.calls,calls)

    def test_acceptance_and_current_profile_are_verified_separately(self):
        review=self.review()
        self.assertEqual(self.writes(),[])
        command=self.activate(review)
        self.assertEqual((command['status'],command['http_status']),('accepted',200))
        self.assertEqual(command['profile_verification']['profile_id'],HOME)
        self.assertIs(command['profile_verification']['matches'],False)
        self.service.client.active=SECOND
        self.service.client.resource['data']['attributes']['workAreas']=[{'workAreaId':9,'name':'Orchard lawn'}]
        workspace=self.service.verify_command(REQUEST)
        checked=workspace['commands'][0]
        self.assertEqual(checked['profile_verification']['profile_id'],SECOND)
        self.assertIs(checked['profile_verification']['matches'],True)
        self.assertEqual(workspace['snapshot']['work_areas'],[{'workAreaId':9,'name':'Orchard lawn'}])
        self.activate(review)
        self.assertEqual(self.writes(),[('POST',PATH+'/'+SECOND,None)])

    def test_changed_list_and_already_current_profile_never_send(self):
        review=self.review()
        self.service.client.names[SECOND]='Renamed orchard'
        command=self.activate(review)
        self.assertEqual(command['status'],'not_sent')
        self.assertIn('profiles changed',command['message'].lower())
        current=self.activate(self.review(),'46719dca-43ac-4652-a0bc-2b4a35bd9a73',HOME)
        self.assertEqual(current['status'],'not_sent')
        self.assertEqual(self.writes(),[])

    def test_offline_mower_does_not_accept_activation(self):
        self.service.client.resource['data']['attributes']['metadata']['connected']=False
        result=self.activate(self.review())
        self.assertEqual(result['status'],'not_sent')
        self.assertIn('connection',result['message'])
        self.assertEqual(self.writes(),[])

    def test_uncertain_activation_remains_single_and_accepts_a_read_only_check(self):
        self.service.client.fail_activation=True
        review=self.review()
        self.assertEqual(self.activate(review)['status'],'uncertain')
        self.assertEqual(self.service.site_map()['status'],'profile_refresh_required')
        self.service.client.active=None
        checked=self.service.verify_command(REQUEST)['commands'][0]
        self.assertIsNone(checked['profile_verification']['matches'])
        self.activate(review)
        self.assertEqual(self.writes(),[('POST',PATH+'/'+SECOND,None)])

    def test_profile_activation_requires_fresh_map_and_preserves_archived_export(self):
        before=self.service.site_map(download=True)
        existing=self.service.details('calendar',7,download=True)
        self.assertEqual(existing['status'],'ready')
        self.activate(self.review())
        self.assertEqual(self.service.site_map()['status'],'profile_refresh_required')
        self.assertEqual(self.service.details('calendar',7)['status'],'not_downloaded')
        self.assertTrue((self.service.maps.directory(MOWER)/before['source_file']).exists())
        self.service.client.active=SECOND
        exported=self.service.site_map(download=True)
        self.assertEqual(exported['profile_context'],{'activation_id':REQUEST,'profile_id':SECOND})
        self.assertEqual(self.service.site_map(),exported)
        self.assertTrue((self.service.maps.directory(MOWER)/before['source_file']).exists())
        self.assertEqual(len(self.writes()),1)

    def test_profile_changes_while_export_is_read_leave_prior_map_archived(self):
        before=self.service.site_map(download=True)
        self.activate(self.review())

        def move_to_new_profile(client,_mid):
            client.active=SECOND
            return SVG

        self.service.map_fetcher=move_to_new_profile
        with self.assertRaisesRegex(MapError,'profile changed'):
            self.service.site_map(download=True)
        self.assertEqual(self.service.maps.read(MOWER),before)
        self.assertEqual(self.service.site_map()['status'],'profile_refresh_required')

    def test_schedule_from_before_activation_cannot_edit_the_new_profile(self):
        before=self.service.details('calendar',7,download=True)
        self.activate(self.review())
        self.service.client.active=SECOND
        rejected=self.service.command('46719dca-43ac-4652-a0bc-2b4a35bd9a74','SetCalendar',
            {'area_id':7,'tasks':[],'expected_fingerprint':before['fingerprint']},MOWER)['commands'][0]
        self.assertEqual(rejected['status'],'not_sent')
        self.assertEqual(self.writes(),[('POST',PATH+'/'+SECOND,None)])
        refreshed=self.service.details('calendar',7,download=True)
        self.assertNotEqual(refreshed['fingerprint'],before['fingerprint'])
        accepted=self.service.command('46719dca-43ac-4652-a0bc-2b4a35bd9a75','SetCalendar',
            {'area_id':7,'tasks':[],'expected_fingerprint':refreshed['fingerprint']},MOWER)['commands'][0]
        self.assertEqual(accepted['status'],'accepted')
        self.assertEqual(self.writes()[-1][1],'/mowers/real-mower/workAreas/7/calendar')

    def test_area_commands_require_the_reviewed_installation_after_activation(self):
        self.activate(self.review())
        self.service.client.active=SECOND
        actions=[('SetArea',{'area_id':7,'changes':{'cuttingHeight':60},'expected':{'cuttingHeight':50}}),
                 ('StartInWorkArea',{'area_id':7,'minutes':10})]
        for index,(kind,params) in enumerate(actions,76):
            operation=self.service.command(f'46719dca-43ac-4652-a0bc-2b4a35bd9a{index}',kind,params,MOWER)['commands'][0]
            self.assertEqual(operation['status'],'not_sent')
            self.assertIn('installation changed',operation['message'])
        self.assertEqual(self.writes(),[('POST',PATH+'/'+SECOND,None)])
        loaded=self.service.details('work-area',7,download=True)
        self.assertEqual(loaded['installation_revision'],self.service.view()['installation_revision'])
        for index,(kind,params) in enumerate(actions,78):
            operation=self.service.command(f'46719dca-43ac-4652-a0bc-2b4a35bd9a{index}',kind,
                {**params,'expected_installation_revision':loaded['installation_revision']},MOWER)['commands'][0]
            self.assertEqual(operation['status'],'accepted')
