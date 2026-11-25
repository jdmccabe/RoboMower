"""Recovery evidence is selected and projected from the local archive."""
from datetime import datetime, timedelta
import json
from pathlib import Path
import tempfile
import unittest

from fastapi.testclient import TestClient

from .main import create_app
from .service import CompanionService
from .store import Store
from .test_service import FakeClient


PATH = '/api/recovery-reports'
MOWER = 'real-mower'


class RecoveryReportTests(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).resolve().parents[1] / 'private/test-workspaces'
        root.mkdir(parents=True, exist_ok=True)
        folder = tempfile.TemporaryDirectory(dir=root)
        self.addCleanup(folder.cleanup)
        self.store = Store(Path(folder.name) / 'observations.sqlite3')
        self.service = CompanionService(self.store, FakeClient)
        self.addCleanup(self.service.close)

    def report(self, seconds, state, code=0, source='cloud', mower=MOWER):
        receipt = datetime.fromisoformat(self.service.snapshot['observed_at']) + timedelta(seconds=seconds)
        return {'source':source, 'mower':{'id':mower}, 'observed_at':receipt.isoformat(),
                'source_timestamp':int(receipt.timestamp()*1000)-1000, 'connected':True, 'battery_percent':42,
                'status':{'state':state, 'activity':'NOT_APPLICABLE', 'error_code':code, 'error_confirmable':code>0},
                'capabilities':{'canConfirmError':True, 'position':True}, 'positions':[{'latitude':45.1,'longitude':-90.2}]}

    def legacy(self, name, snapshot, kind, data):
        event = {'id':name, 'source':snapshot['source'], 'mower_id':snapshot['mower']['id'], 'kind':kind,
                 'observed_at':snapshot['observed_at'], 'source_timestamp':snapshot['source_timestamp'], 'data':data}
        with self.store.connect() as db:
            db.execute('INSERT INTO activity_events(id,source,mower_id,observed_at,notice,payload) VALUES(?,?,?,?,?,?)',
                       (name, event['source'], event['mower_id'], event['observed_at'], 0, json.dumps(event)))

    def read(self, client, mower=MOWER):
        return client.get(PATH, params={'expected_mower_id':mower})

    def test_old_transitions_keep_missing_fields_and_current_mower_isolation(self):
        with TestClient(create_app(self.service)) as client:
            self.service.connect('synthetic-key','synthetic-secret')
            calls = list(self.service.client.calls)
            stopped = self.report(-1,'STOPPED')
            self.legacy('legacy-stop',stopped,'activity',{'current':stopped['status'],'across_gap':True})
            self.legacy('legacy-fault',self.report(-2,'ERROR',9),'fault',{'error_code':9})
            self.legacy('other-stop',self.report(-1,'STOPPED',mower='other-mower'),'activity',{'current':stopped['status']})
            self.store.append(self.report(-1,'STOPPED',source='demo'))
            response = self.read(client)
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.json()['mower_id'],MOWER)
            reports = response.json()['reports']
            self.assertEqual([item['id'] for item in reports],['transition:legacy-stop','transition:legacy-fault'])
            self.assertTrue(reports[0]['across_gap'])
            self.assertEqual(reports[0]['snapshot']['status']['state'],'STOPPED')
            self.assertEqual(reports[0]['snapshot']['status']['error_code'],0)
            self.assertEqual(reports[1]['snapshot']['status']['error_code'],9)
            self.assertIsNone(reports[1]['snapshot']['status']['state'])
            for item in reports:
                report = item['snapshot']
                self.assertIsNone(report['connected'])
                self.assertIsNone(report['battery_percent'])
                self.assertEqual(report['capabilities'],{})
            self.assertEqual(self.read(client,'other-mower').status_code,400)
            self.assertEqual(self.service.client.calls,calls)
            self.service.demo()
            self.assertEqual(self.read(client).status_code,400)

    def test_same_sample_context_and_prefer_saved_observation_on_overlap(self):
        with TestClient(create_app(self.service)) as client:
            self.service.connect('synthetic-key','synthetic-secret')
            initial = self.report(1,'ERROR',9)
            changed = self.report(2,'ERROR',16)
            self.service.activity_log.observe(initial)
            self.service.activity_log.observe(changed)
            self.store.append(initial)
            reports = self.read(client).json()['reports']
            self.assertEqual([item['kind'] for item in reports],['transition','observation'])
            self.assertEqual([item['snapshot']['status']['error_code'] for item in reports],[16,9])
            for item in reports:
                report = item['snapshot']
                self.assertIs(report['connected'],True)
                self.assertEqual(report['battery_percent'],42)
                self.assertEqual(report['capabilities'],{'canConfirmError':True})
                self.assertIs(report['status']['error_confirmable'],True)
                self.assertNotIn('positions',report)
