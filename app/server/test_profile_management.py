"""Profile edits through the documented cloud routes with an isolated fixture."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

from .mowing_profiles import CREATE_PROFILE, DELETE_PROFILE, RENAME_PROFILE
from .service import ApiError, CompanionService
from .store import Store
from .test_mowing_profiles import HOME, MOWER, PATH, SECOND, ProfileClient
from .test_site_map import SVG


NEW='102'


class ManagementClient(ProfileClient):
    def __init__(self,*args):
        super().__init__(*args)
        self.fail_after_create=False
        self.delay_delete=False
        self.reported_current=None
        self.rename_response_id=None

    def request(self,method,path,payload=None):
        if method=='GET' and path==PATH+'/current' and self.reported_current:
            self.calls.append((method,path,payload))
            row=self.resource_for(self.reported_current)
            row['attributes']['active']=True
            return 200,{'data':row}
        if method=='POST' and path==PATH:
            self.calls.append((method,path,payload))
            self.names[NEW]=payload['data']['attributes']['name']
            if self.fail_after_create: raise ApiError('Synthetic lost create response')
            return 200,{'data':self.resource_for(NEW)}
        if method=='PATCH' and path==PATH+'/current':
            self.calls.append((method,path,payload))
            self.names[self.active]=payload['data']['attributes']['name']
            return 200,{'data':self.resource_for(self.rename_response_id or self.active)}
        if method=='DELETE' and path.startswith(PATH+'/'):
            self.calls.append((method,path,payload))
            if not self.delay_delete: self.names.pop(path.removeprefix(PATH+'/'))
            return 200,{}
        return super().request(method,path,payload)


class ProfileManagementTests(unittest.TestCase):
    def setUp(self):
        root=Path(__file__).resolve().parents[1]/'private/test-workspaces'
        root.mkdir(parents=True,exist_ok=True)
        temp=TemporaryDirectory(dir=root)
        self.addCleanup(temp.cleanup)
        self.service=CompanionService(Store(Path(temp.name)/'management.sqlite3'),ManagementClient,map_fetcher=lambda *_:SVG)
        self.addCleanup(self.service.close)
        self.service.connect('fixture-key','fixture-secret')
        self.client=self.service.client

    def params(self,profile=HOME,**fields):
        review=self.service.details('profiles',download=True)['data']['review']
        return {'profile_id':profile,'expected_profile_revision':review['revision'],**fields}

    def execute(self,kind,params,request=None):
        return self.service.command(request or str(uuid4()),kind,params,MOWER)['commands'][0]

    def writes(self):
        return [call for call in self.client.calls if isinstance(call,tuple) and call[0] in ('POST','PATCH','DELETE')]

    def test_copy_uses_fixed_body_and_observes_new_inactive_identity(self):
        before=self.service.site_map(download=True)
        params=self.params(name='Spring yard')
        self.assertEqual(self.writes(),[])
        operation=self.execute(CREATE_PROFILE,params)
        self.assertEqual(self.writes(),[('POST',PATH,{'data':{'type':'profile','attributes':{'name':'Spring yard'}}})])
        self.assertEqual((operation['status'],operation['http_status']),('accepted',200))
        self.assertIs(operation['profile_verification']['matches'],True)
        self.assertEqual(operation['profile_verification']['profile_id'],NEW)
        cached=self.service.details('profiles')['data']['review']
        self.assertEqual(cached['current_profile_id'],HOME)
        self.assertIn({'profile_id':NEW,'name':'Spring yard','active':False},cached['profiles'])
        self.assertEqual(self.service.site_map(),before)

    def test_rename_targets_only_current_and_uses_documented_integer_id(self):
        renamed=self.execute(RENAME_PROFILE,self.params(name='North yard'))
        self.assertEqual(self.writes(),[('PATCH',PATH+'/current',{'data':{'id':int(HOME),'type':'profile',
                            'attributes':{'name':'North yard'}}})])
        self.assertEqual((renamed['status'],renamed['profile_verification']['profile_id']),('accepted',HOME))
        self.assertIs(renamed['profile_verification']['matches'],True)
        rejected=self.execute(RENAME_PROFILE,self.params(SECOND,name='Wrong profile'))
        self.assertEqual(rejected['status'],'not_sent')
        self.assertEqual(len(self.writes()),1)

    def test_wide_current_id_stays_exact_when_rename_body_id_is_optional(self):
        self.client.active=SECOND
        result=self.execute(RENAME_PROFILE,self.params(SECOND,name='Orchard 2'))
        self.assertIs(result['profile_verification']['matches'],True)
        self.assertEqual(result['profile_verification']['profile_id'],SECOND)
        self.assertEqual(self.writes(),[('PATCH',PATH+'/current',{'data':{'type':'profile','attributes':{'name':'Orchard 2'}}})])

    def test_delete_inactive_distinguishes_acknowledgement_from_absence(self):
        self.client.delay_delete=True
        operation=self.execute(DELETE_PROFILE,self.params(SECOND))
        self.assertEqual(operation['status'],'accepted')
        self.assertIs(operation['profile_verification']['matches'],False)
        self.client.names.pop(SECOND)
        verified=self.service.verify_command(operation['id'])['commands'][0]
        self.assertIs(verified['profile_verification']['matches'],True)
        self.assertEqual(self.writes(),[('DELETE',PATH+'/'+SECOND,None)])
        active=self.execute(DELETE_PROFILE,self.params(HOME))
        self.assertEqual(active['status'],'not_sent')
        self.assertEqual(len(self.writes()),1)

    def test_changed_list_or_current_report_blocks_all_profile_edits(self):
        params=self.params(SECOND)
        self.client.names[SECOND]='Changed elsewhere'
        rejected=self.execute(DELETE_PROFILE,params)
        self.assertEqual(rejected['status'],'not_sent')
        self.client.reported_current=SECOND
        for kind,profile,changes in [(CREATE_PROFILE,HOME,{'name':'New'}),(RENAME_PROFILE,HOME,{'name':'New'}),
                                     (DELETE_PROFILE,SECOND,{})]:
            with self.subTest(kind=kind):
                result=self.execute(kind,self.params(profile,**changes))
                self.assertEqual(result['status'],'not_sent')
                self.assertIn('current profile changed',result['message'].lower())
        self.assertEqual(self.writes(),[])

    def test_empty_profile_report_cannot_confirm_deletion(self):
        self.client.delay_delete=True
        operation=self.execute(DELETE_PROFILE,self.params(SECOND))
        self.client.names.clear()
        result=self.service.verify_command(operation['id'])['commands'][0]
        self.assertIsNone(result['profile_verification']['matches'])
        self.assertEqual(len(self.writes()),1)

    def test_lost_create_reply_uses_list_difference_without_resending(self):
        self.client.fail_after_create=True
        params=self.params(name='Orchard')
        request=str(uuid4())
        self.assertEqual(self.execute(CREATE_PROFILE,params,request)['status'],'uncertain')
        result=self.service.verify_command(request)['commands'][0]
        self.assertIs(result['profile_verification']['matches'],True)
        self.assertEqual(result['profile_verification']['profile_id'],NEW)
        self.execute(CREATE_PROFILE,params,request)
        self.assertEqual(len(self.writes()),1)

    def test_multiple_unattributed_copies_leave_verification_unknown(self):
        self.client.fail_after_create=True
        operation=self.execute(CREATE_PROFILE,self.params(name='Spring yard'))
        self.client.names['103']='Spring yard'
        result=self.service.verify_command(operation['id'])['commands'][0]
        self.assertIsNone(result['profile_verification']['matches'])
        self.assertEqual(len(self.writes()),1)

    def test_conflicting_rename_response_leaves_outcome_uncertain(self):
        self.client.rename_response_id=SECOND
        result=self.execute(RENAME_PROFILE,self.params(name='Unexpected'))
        self.assertEqual(result['status'],'uncertain')
        self.assertIsNone(result['profile_verification']['matches'])
        self.assertEqual(len(self.writes()),1)
