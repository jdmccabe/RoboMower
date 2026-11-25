from pathlib import Path
import tempfile
import unittest
from fastapi.testclient import TestClient
from .main import create_app
from .service import CompanionService
from .store import Store
from .test_map_location_service import Client,Bridge


class ActivityServiceTests(unittest.TestCase):
    def setUp(self):
        root=Path(__file__).resolve().parents[1]/'private/test-workspaces';root.mkdir(parents=True,exist_ok=True)
        self.temp=tempfile.TemporaryDirectory(dir=root);self.addCleanup(self.temp.cleanup)
        self.service=CompanionService(Store(Path(self.temp.name)/'data.sqlite3'),Client,location_bridge=Bridge())
        self.addCleanup(self.service.close)

    def test_http_preferences_conflicts_and_local_target_boundaries(self):
        with TestClient(create_app(self.service)) as client:
            prefs=client.get('/api/preferences').json()
            body={'revision':prefs['revision'],'values':{**prefs['values'],'time_format':'24'}}
            self.assertEqual(client.post('/api/preferences',json=body).status_code,200)
            self.assertEqual(client.post('/api/preferences',json=body).status_code,400)
            self.assertEqual(client.post('/api/preferences',json=body,headers={'Origin':'https://example.test'}).status_code,403)
            self.assertEqual(client.get('/api/activity').json()['source'],'demo')
            client.post('/api/connect',json={'key':'fixture-key','secret':'fixture-secret'})
            result=client.get('/api/activity').json()
            self.assertEqual(result['source'],'cloud');self.assertEqual(result['events'][0]['kind'],'baseline')
            self.assertEqual(result['commands'],[])
            self.assertEqual(client.post('/api/activity/read',json={'expected_source':'cloud','expected_mower_id':'other','ids':[]}).status_code,400)
            self.assertEqual(client.get('/api/jobs').json()['mower_id'],'location-fixture')
            client.post('/api/demo')
            self.assertEqual(client.get('/api/activity').json()['events'],[])

    def test_saved_map_comparison_is_local_and_selected_mower_bound(self):
        with TestClient(create_app(self.service)) as client:
            client.post('/api/connect',json={'key':'fixture-key','secret':'fixture-secret'})
            raw=b'<svg><polygon fill="green" points="0,0 1000,0 1000,1000"/></svg>'
            saved=self.service.maps.save('location-fixture',raw)
            listing=client.get('/api/site-map/revisions').json()
            self.assertEqual(listing['versions'][0]['source_sha256'],saved['source_sha256'])
            body={'expected_mower_id':'location-fixture','before_sha256':saved['source_sha256'],'after_sha256':saved['source_sha256']}
            self.assertEqual(client.post('/api/site-map/compare',json={**body,'expected_mower_id':'other'}).status_code,400)
            self.assertEqual(client.post('/api/site-map/compare',json={**body,'before_sha256':'../latest'}).status_code,422)
            result=client.post('/api/site-map/compare',json=body)
            self.assertEqual(result.status_code,200);self.assertEqual(result.json()['counts']['unchanged'],1)
            self.assertEqual(self.service.maps.read('location-fixture')['source_sha256'],saved['source_sha256'])
            self.assertEqual(self.service.store.commands('location-fixture'),[])

    def test_ground_notes_require_selected_map_and_never_send_mower_commands(self):
        with TestClient(create_app(self.service)) as client:
            from .test_ground_notes import entry
            client.post('/api/connect',json={'key':'fixture-key','secret':'fixture-secret'})
            raw=b'<svg><polygon fill="green" points="0,0 10000,0 10000,10000"/></svg>'
            saved=self.service.maps.save('location-fixture',raw)
            body={'expected_source':'cloud','expected_mower_id':'location-fixture','expected_map_sha256':saved['source_sha256'],'entry':entry()}
            self.assertEqual(client.post('/api/ground-notes',json={**body,'expected_map_sha256':'f'*64}).status_code,400)
            self.assertEqual(client.post('/api/ground-notes',json={**body,'expected_mower_id':'other'}).status_code,400)
            result=client.post('/api/ground-notes',json=body)
            self.assertEqual(result.status_code,200);self.assertEqual(len(result.json()['entries']),1)
            self.assertEqual(self.service.store.commands('location-fixture'),[])
            client.post('/api/demo');self.assertEqual(client.get('/api/ground-notes').json()['entries'],[])

    def test_diagnostic_capture_only_reads_and_redacted_export_is_workspace_bound(self):
        import json
        calls=[]
        def request(method,path,body=None):
            calls.append((method,path));return 200,{'data':{'attributes':{'messages':[]}}}
        with TestClient(create_app(self.service)) as client:
            client.post('/api/connect',json={'key':'fixture-key','secret':'fixture-secret'})
            self.service.client.request=request
            body={'expected_source':'cloud','expected_mower_id':'location-fixture'}
            self.assertEqual(client.post('/api/diagnostics/capture',json={**body,'expected_mower_id':'other'}).status_code,400)
            result=client.post('/api/diagnostics/capture',json=body)
            self.assertEqual(result.status_code,200);self.assertTrue(result.json()['messages_fresh'])
            self.assertEqual(calls,[('GET','/mowers/location-fixture/messages')])
            self.assertEqual(self.service.store.count('cloud','location-fixture'),1)
            self.assertEqual(self.service.store.commands('location-fixture'),[])
            self.assertEqual(len(list((self.service.store.path.parent/'diagnostics').glob('*.json'))),1)
            wrong=client.get('/api/diagnostics/export?expected_mower_id=other&expected_source=cloud')
            self.assertEqual(wrong.status_code,400)
            export=client.get('/api/diagnostics/export?expected_mower_id=location-fixture&expected_source=cloud')
            self.assertNotIn('location-fixture',export.text)
            self.assertEqual(len(json.loads(export.json()['payload_json'])['observations']),1)

    def test_failed_message_refresh_preserves_the_captured_observation(self):
        from .service import ApiError
        with TestClient(create_app(self.service)) as client:
            client.post('/api/connect',json={'key':'fixture-key','secret':'fixture-secret'})
            def fail(*args):raise ApiError('Fixture messages unavailable')
            self.service.client.request=fail
            result=client.post('/api/diagnostics/capture',json={'expected_source':'cloud','expected_mower_id':'location-fixture'})
            self.assertEqual(result.status_code,200);self.assertEqual(result.json()['status'],'partial')
            self.assertTrue(result.json()['snapshot_recorded']);self.assertFalse(result.json()['messages_fresh'])
            self.assertEqual(self.service.store.count('cloud','location-fixture'),1)
            self.assertEqual(self.service.store.commands('location-fixture'),[])

    def test_history_cleanup_requires_preview_confirmation_and_current_workspace(self):
        with TestClient(create_app(self.service)) as client:
            client.post('/api/connect',json={'key':'fixture-key','secret':'fixture-secret'});self.service.record_once()
            def forbidden(*args):raise AssertionError('Privacy operations must not read the mower')
            self.service.client.mower=forbidden
            body={'expected_source':'cloud','expected_mower_id':'location-fixture','operation':'redact_positions','older_than_days':0}
            self.assertEqual(client.post('/api/privacy/preview',json={**body,'expected_mower_id':'other'}).status_code,400)
            plan=client.post('/api/privacy/preview',json=body).json();self.assertEqual(plan['affected_records'],1)
            action={k:v for k,v in body.items() if k!='older_than_days'};action.update(cutoff=plan['cutoff'],preview_hash=plan['preview_hash'])
            self.assertEqual(client.post('/api/privacy/apply',json=action).status_code,422)
            result=client.post('/api/privacy/apply',json={**action,'confirmation':'apply-previewed-history-change'})
            self.assertEqual(result.status_code,200);self.assertEqual(result.json()['changed_records'],1)
            self.assertEqual(self.service.history()[0]['positions'],[])
            self.assertEqual(self.service.store.commands('location-fixture'),[])

    def test_saved_message_archive_survives_detail_replacement_and_exports_without_reads(self):
        calls=[]
        def request(method,path,body=None):
            calls.append((method,path));return 200,{'data':{'attributes':{'messages':[{'code':9,'time':1000*len(calls),'severity':'ERROR','latitude':45.0,'longitude':12.0}]}}}
        with TestClient(create_app(self.service)) as client:
            client.post('/api/connect',json={'key':'fixture-key','secret':'fixture-secret'});self.service.client.request=request
            client.post('/api/details/messages/download');client.post('/api/details/messages/download')
            self.assertEqual(len(self.service.store.detail('location-fixture','messages','')['data']['messages']),1)
            mapped=client.get('/api/fault-reports').json()
            self.assertEqual(mapped['counts']['trapped'],2);self.assertEqual(mapped['status'],'needs_registration')
            export=client.get('/api/messages/archive/export')
            self.assertEqual(len(export.content.splitlines()),2);self.assertEqual(len(calls),2)
            self.assertEqual(self.service.store.commands('location-fixture'),[])


if __name__=='__main__':unittest.main()
