import tempfile
from pathlib import Path
from datetime import datetime, timedelta, timezone
import unittest
import threading
from unittest.mock import patch

from fastapi.testclient import TestClient
from .main import create_app
from .service import ApiError, CompanionService, demo_snapshot, normalize
from .store import Store
from .test_site_map import SVG


RESOURCE = {'data': {'id': 'real-mower', 'attributes': {
    'system': {'name': 'Actual mower', 'model': '440 iQ'},
    'mower': {'state': 'STOPPED', 'errorCode': 0},
    'metadata': {'connected': False, 'statusTimestamp': 123456789},
    'battery': {'batteryPercent': 0},
    'positions': [{'latitude': 45.1, 'longitude': -90.2}],
}}}


class FakeClient:
    def __init__(self, key=None, secret=None):
        self.calls = []
        self.fail = False

    def mowers(self):
        self.calls.append('list')
        return {'data': [RESOURCE['data']]}

    def mower(self, mid):
        self.calls.append(('read', mid))
        if self.fail:
            raise ApiError('Test network failure')
        return RESOURCE

    def close(self):
        self.calls.append('revoke')


class CompanionTests(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).resolve().parents[1] / 'private' / 'test-workspaces'
        root.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=root)
        self.assertTrue(Path(self.temp.name).resolve().is_relative_to(root.resolve()))
        self.addCleanup(self.temp.cleanup)
        self.store = Store(Path(self.temp.name) / 'observations.sqlite3')
        self.service = CompanionService(self.store, FakeClient)
        self.addCleanup(self.service.close)

    def test_background_status_without_recording(self):
        service = self.service
        service.connect('key', 'test')
        service.snapshot['observed_at'] = '2025-01-01T00:00:00+00:00'
        with patch.dict(RESOURCE['data']['attributes']['mower'], errorCode=15, workAreaId=753):
            service.refresh_status_if_due()
        service.refresh_status_if_due()
        self.assertEqual(service.snapshot['status']['error_code'], 15)
        self.assertEqual(service.snapshot['status']['work_area_id'], 753)
        self.assertEqual(service.history(), [])
        self.assertFalse(service.recording)

    def test_cloud_position_poll_budget_leaves_time_for_display_refresh(self):
        self.service.connect('key','test')
        self.service.snapshot['observed_at']=(datetime.now(timezone.utc)-timedelta(seconds=46)).isoformat()
        before=len(self.service.client.calls)
        self.service.refresh_status_if_due()
        self.assertEqual(len(self.service.client.calls),before+1)
        self.service.refresh_status_if_due()
        self.assertEqual(len(self.service.client.calls),before+1)

    def test_failed_poll_retains_snapshot_and_backs_off(self):
        service = self.service
        service.connect('key', 'test')
        service.snapshot['observed_at'] = '2025-01-01T00:00:00+00:00'
        before = service.snapshot
        service.client.fail = True
        service.refresh_status_if_due()
        self.assertTrue(service.view()['status_refresh_failed'])
        service.client.fail = False
        service.refresh_status_if_due()
        self.assertIs(service.snapshot, before)
        service.status_retry_at = 0
        service.refresh_status_if_due()
        self.assertFalse(service.view()['status_refresh_failed'])
        self.assertIsNot(service.snapshot, before)

    def test_normalization_preserves_unknowns_zero_and_source_time(self):
        s = normalize(RESOURCE)
        self.assertEqual(s['battery_percent'], 0)
        self.assertEqual(s['status']['error_code'], 0)
        self.assertIsNone(s['status']['activity'])
        self.assertIs(s['connected'], False)
        self.assertEqual(s['source_timestamp'], 123456789)
        self.assertNotIn('timestamp', s['positions'][0])

    def test_demo_and_real_records_survive_restart_without_mixing(self):
        self.service.record_once()
        self.assertEqual(len(self.service.history()), 1)
        self.service.connect('key', 'never-persist-this-secret')
        self.assertEqual(len(self.service.history()), 0)
        self.service.record_once()
        reopened = Store(self.store.path)
        self.assertEqual(len(reopened.recent('cloud', 'real-mower')), 1)
        self.assertEqual(len(reopened.recent('demo', 'example-mower')), 1)
        self.assertNotIn('never-persist-this-secret', self.store.path.read_bytes().decode('latin1'))

    def test_no_network_before_explicit_connection_or_during_workspace_reads(self):
        with patch('app.server.service.Client', side_effect=AssertionError('Unexpected cloud call')):
            self.assertEqual(self.service.view()['mode'], 'demo')
        self.service.connect('key', 'secret')
        calls = self.service.client.calls[:]
        self.service.view()
        self.service.view()
        self.assertEqual(self.service.client.calls, calls)
        self.assertFalse(self.service.recording)

    def test_failed_connect_keeps_existing_workspace_and_revokes_candidate(self):
        failed = FakeClient()
        failed.fail = True
        self.service.client_factory = lambda *args: failed
        with self.assertRaises(ApiError):
            self.service.connect('key', 'secret')
        self.assertEqual(self.service.view()['mode'], 'demo')
        self.assertEqual(failed.calls[-1], 'revoke')

    def test_selected_mower_must_belong_to_account(self):
        self.service.connect('key', 'secret')
        calls = self.service.client.calls[:]
        with self.assertRaises(ValueError):
            self.service.refresh('different-account-mower')
        self.assertEqual(self.service.client.calls, calls)

    def test_recorder_does_not_retry_failed_read(self):
        self.service.connect('key', 'secret')
        self.service.client.fail = True
        self.service.set_recording(True)
        with patch.object(self.service.stop_event, 'wait', side_effect=[False, False, True]):
            self.service._loop()
        reads = [c for c in self.service.client.calls if isinstance(c, tuple)]
        self.assertEqual(len(reads), 2)  # initial connect + exactly one failed recording
        self.assertFalse(self.service.recording)
        self.assertIn('paused', self.service.last_error)
        self.assertEqual(self.service.view()['recording']['count'], 0)

    def test_disconnect_stops_recorder_and_restores_only_demo_history(self):
        self.service.connect('key', 'secret')
        old = self.service.client
        self.service.set_recording(True)
        self.service.demo()
        self.assertFalse(self.service.recording)
        self.assertIsNone(self.service.client)
        self.assertEqual(old.calls[-1], 'revoke')
        self.assertEqual(self.service.view()['mode'], 'demo')

    def test_http_surface_has_only_fixed_commands_and_no_arbitrary_writes(self):
        with TestClient(create_app(self.service)) as client:
            for path in ('start', 'pause', 'park', 'actions', 'firmware', 'settings', 'rpc'):
                self.assertIn(client.post('/api/' + path, json={}).status_code, (404, 405))
            self.assertFalse(client.get('/api/health').json()['read_only'])
            self.assertEqual(client.get('/api/workspace').headers['cache-control'], 'no-store')

    def test_cross_origin_and_host_restrictions_and_secret_validation(self):
        with TestClient(create_app(self.service)) as client:
            r = client.post('/api/connect', json={'key':'x','secret':'private-value'}, headers={'Origin':'https://untrusted.example'})
            self.assertEqual(r.status_code, 403)
            self.assertNotIn('private-value', r.text)
            self.assertEqual(client.post('/api/connect', json={'key':'only-key'}).status_code, 422)
            r = client.post('/api/connect', json={'key':{'invalid':'private-value'},'secret':'private-value'})
            self.assertEqual(r.status_code, 422)
            self.assertNotIn('private-value', r.text)
            self.assertEqual(client.get('/api/workspace', headers={'Host':'untrusted.example'}).status_code, 400)

    def test_recording_interval_and_demo_continuous_recording_rejected(self):
        with TestClient(create_app(self.service)) as client:
            self.assertEqual(client.post('/api/recording', json={'enabled':True,'interval_seconds':5}).status_code, 422)
            self.assertEqual(client.post('/api/recording', json={'enabled':True,'interval_seconds':60}).status_code, 400)
            self.assertEqual(client.post('/api/record-once').json()['recording']['count'], 1)
            exported = client.get('/api/export')
            self.assertEqual(exported.json()['observations'][0]['source'], 'demo')
            self.assertIn('attachment', exported.headers['content-disposition'])

    def test_map_requires_connected_mower_and_does_not_fetch_during_cache_reads(self):
        calls = []
        self.service.map_fetcher = lambda client, mid: (calls.append(mid) or SVG)
        self.assertEqual(self.service.site_map(download=True)['status'], 'not_connected')
        self.service.connect('key', 'secret')
        self.assertEqual(self.service.site_map()['status'], 'not_downloaded')
        self.assertEqual(calls, [])
        downloaded = self.service.site_map(download=True)
        self.assertEqual(downloaded['geometry_count'], 5)
        self.assertEqual(calls, ['real-mower'])
        self.assertEqual(self.service.site_map()['source_sha256'], downloaded['source_sha256'])
        self.assertEqual(calls, ['real-mower'])
        self.service.demo()
        self.assertEqual(self.service.site_map()['status'], 'not_connected')

    def test_map_http_download_and_cached_read_are_local_read_only_operations(self):
        self.service.map_fetcher = lambda *args: SVG
        with TestClient(create_app(self.service)) as client:
            client.post('/api/connect', json={'key':'test-key','secret':'test-secret'})
            self.assertEqual(client.get('/api/site-map').json()['status'], 'not_downloaded')
            result = client.post('/api/site-map/download')
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.json()['counts']['transport_path'], 1)
            self.assertEqual(client.get('/api/site-map').headers['cache-control'], 'no-store')
            self.assertFalse(client.get('/api/workspace').json()['read_only'])

    def test_successful_login_is_saved_and_restored_without_reentering_credentials(self):
        self.service.connect('persisted-key', 'persisted-secret')
        saved = self.service.vault.load()
        self.assertEqual(saved['key'], 'persisted-key')
        self.assertNotIn(b'persisted-secret', self.service.vault.path.read_bytes())
        restored = CompanionService(self.store, FakeClient)
        self.addCleanup(restored.close)
        restored.restore_saved()
        view = restored.view()
        self.assertEqual(view['mode'], 'live')
        self.assertEqual(view['connection']['state'], 'connected')
        self.assertEqual(view['connection']['source'], 'saved')
        self.assertTrue(view['connection']['saved_credentials'])

    def test_failed_new_login_is_visible_and_does_not_replace_good_saved_login(self):
        self.service.connect('good-key', 'good-secret')
        old = self.service.client
        failed = FakeClient(); failed.fail = True
        self.service.client_factory = lambda *args: failed
        with self.assertRaises(ApiError): self.service.connect('bad-key', 'bad-secret')
        self.assertIs(self.service.client, old)
        self.assertEqual(self.service.vault.load()['key'], 'good-key')
        self.assertEqual(self.service.view()['connection']['state'], 'failed')
        self.assertTrue(self.service.view()['connection']['active'])

    def test_connection_progress_can_be_read_while_cloud_request_waits(self):
        entered, release = threading.Event(), threading.Event()
        class WaitingClient(FakeClient):
            def mowers(self):
                entered.set()
                release.wait(3)
                return super().mowers()
        self.service.client_factory = WaitingClient
        worker = threading.Thread(target=lambda: self.service.connect('key','secret'))
        worker.start()
        try:
            self.assertTrue(entered.wait(2))
            self.assertEqual(self.service.view()['connection']['state'], 'connecting')
        finally:
            release.set(); worker.join(4)
        self.assertFalse(worker.is_alive())

    def test_forget_saved_credentials_disconnects_and_removes_only_the_vault(self):
        self.service.connect('key','secret')
        self.service.record_once()
        self.service.forget_credentials()
        self.assertFalse(self.service.vault.available)
        self.assertEqual(self.service.view()['mode'], 'demo')
        self.assertEqual(self.store.count('cloud','real-mower'), 1)


if __name__ == '__main__':
    unittest.main()
