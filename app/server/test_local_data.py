import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
import zipfile
from fastapi.testclient import TestClient

from .service import CompanionService
from .store import Store
from .test_service import FakeClient
from .test_site_map import SVG
from .main import create_app


class LocalDataTests(unittest.TestCase):
    def setUp(self):
        root=Path(__file__).resolve().parents[1]/'private/test-workspaces';root.mkdir(parents=True,exist_ok=True)
        self.temp=tempfile.TemporaryDirectory(dir=root);self.addCleanup(self.temp.cleanup)
        self.s=CompanionService(Store(Path(self.temp.name)/'observations.sqlite3'),FakeClient,map_fetcher=lambda *a:SVG)
        self.addCleanup(self.s.close)

    def test_maintenance_survives_restart_and_separates_sources(self):
        entry={'id':'74422900-1000-4000-8000-000000000001','category':'seal','performed_on':'2026-11-02','note':'Replaced chassis seal'}
        self.s.add_maintenance(entry)
        self.assertEqual(self.s.maintenance()['entries'][0]['category'],'seal')
        self.s.connect('fixture-key','do-not-export-this-secret')
        self.assertEqual(self.s.maintenance()['entries'],[])
        self.s.add_maintenance({**entry,'id':'74422900-1000-4000-8000-000000000002','category':'blades'})
        self.assertEqual(Store(self.s.store.path).maintenance('cloud','real-mower')[0]['note'],entry['note'])
        self.s.remove_maintenance(entry['id'])
        self.assertEqual(len(self.s.maintenance()['entries']),1)
        self.s.demo()
        self.assertEqual(len(self.s.maintenance()['entries']),1)

    def test_installation_backup_hashes_and_scope_exclude_credentials_and_other_sources(self):
        self.s.record_once()
        self.s.connect('fixture-key','do-not-export-this-secret')
        self.s.record_once();self.s.site_map(download=True)
        raw=self.s.installation_backup()
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            manifest=json.loads(archive.read('manifest.json'))
            self.assertEqual(manifest['purpose'],'reference_export_not_restore_package')
            self.assertEqual(manifest['source'],'cloud')
            for name,digest in manifest['sha256'].items():
                data=archive.read(name)
                self.assertEqual(hashlib.sha256(data).hexdigest(),digest)
                self.assertNotIn(b'do-not-export-this-secret',data)
                self.assertNotIn(b'example-mower',data)
            records=archive.read('observations.ndjson').splitlines()
            self.assertEqual(len(records),1)
            self.assertEqual(json.loads(records[0])['source'],'cloud')
            self.assertIn('installation-map.json',archive.namelist())
            self.assertIn('app-preferences.json',archive.namelist())
            self.assertEqual(json.loads(archive.read('activity.json'))['source'],'cloud')
            self.assertEqual(json.loads(archive.read('ground-notes.json'))['source'],'cloud')
            self.assertIn('archived-messages.json',archive.namelist())
            self.assertIn('native-telemetry.json',archive.namelist())

    def test_full_observation_export_does_not_stop_at_100(self):
        for _ in range(103):self.s.record_once()
        self.assertEqual(len(self.s.history()),100)
        self.assertEqual(sum(1 for _ in self.s.full_history()),103)

    def test_backup_cannot_mix_workspaces_when_selection_changes_during_capture(self):
        self.s.connect('fixture-key','fixture-secret')
        original=self.s.store.all_details
        def switch(mid):
            self.s.demo()
            return original(mid)
        self.s.store.all_details=switch
        with zipfile.ZipFile(io.BytesIO(self.s.installation_backup())) as archive:
            self.assertEqual(json.loads(archive.read('snapshot.json'))['source'],'cloud')
            self.assertEqual(json.loads(archive.read('activity.json'))['source'],'cloud')

    def test_maintenance_validation_rejects_invalid_dates_and_unknown_fields(self):
        for bad in ({'id':'bad'}, {'id':'74422900-1000-4000-8000-000000000003','category':'firmware','performed_on':'2026-11-02','note':''},
                    {'id':'74422900-1000-4000-8000-000000000003','category':'seal','performed_on':'2026-02-30','note':''}):
            with self.assertRaises(ValueError): self.s.add_maintenance(bad)
        entry={'id':'74422900-1000-4000-8000-000000000004','category':'seal','performed_on':'2026-11-02','note':''}
        with self.assertRaises(ValueError):self.s.add_maintenance(entry,'other-mower','cloud')
        self.assertEqual(self.s.maintenance()['entries'],[])

    def test_http_export_and_local_record_are_explicit_and_target_bound(self):
        self.s.record_once()
        with TestClient(create_app(self.s)) as client:
            body={'id':'74422900-1000-4000-8000-000000000005','category':'cleaning','performed_on':'2026-11-03','note':'Fixture',
                  'expected_source':'demo','expected_mower_id':'example-mower'}
            self.assertEqual(client.post('/api/maintenance',json={**body,'expected_mower_id':'other'}).status_code,400)
            self.assertEqual(client.post('/api/maintenance',json=body).status_code,200)
            self.assertEqual(client.post('/api/maintenance',json=body).json()['entries'][0]['note'],'Fixture')
            self.assertEqual(len(client.get('/api/maintenance').json()['entries']),1)
            response=client.get('/api/export/all')
            self.assertEqual(response.status_code,200)
            self.assertEqual(len(response.content.splitlines()),1)
            backup=client.get('/api/backups/installation')
            self.assertEqual(backup.status_code,200)
            self.assertTrue(zipfile.is_zipfile(io.BytesIO(backup.content)))


if __name__=='__main__':unittest.main()
