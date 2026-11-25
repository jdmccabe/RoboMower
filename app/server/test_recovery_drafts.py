"""Local draft storage and HTTP boundaries with a fake account."""
from datetime import datetime, timedelta
from pathlib import Path
import tempfile
import unittest

from fastapi.testclient import TestClient

from .main import create_app
from .service import CompanionService
from .store import Store
from .test_service import FakeClient


PATH = '/api/recovery-rule-drafts'
DEMO = {'expected_source':'demo', 'expected_mower_id':'example-mower'}
CLOUD = {'expected_source':'cloud', 'expected_mower_id':'real-mower'}
VALUES = {'error_code':9, 'action':'offer_acknowledgement', 'minimum_battery_percent':25, 'lifetime_hours':24}


class RecoveryDraftTests(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).resolve().parents[1] / 'private/test-workspaces'
        root.mkdir(parents=True, exist_ok=True)
        folder = tempfile.TemporaryDirectory(dir=root)
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'observations.sqlite3'
        self.service = CompanionService(Store(self.path), FakeClient)
        self.addCleanup(self.service.close)

    def save(self, client, target, revision, values=VALUES):
        return client.post(PATH, json={**target, **values, 'expected_revision':revision})

    def test_saved_rule_survives_reopen_and_keeps_workspace_scope(self):
        with TestClient(create_app(self.service)) as client:
            self.service.connect('synthetic-key', 'synthetic-secret')
            cloud_calls = list(self.service.client.calls)
            current = client.get(PATH, params=CLOUD).json()
            result = self.save(client, CLOUD, current['revision'])
            self.assertEqual(result.status_code, 200)
            doc = result.json()
            saved = doc['drafts'][0]
            self.assertEqual({key:saved[key] for key in VALUES}, VALUES)
            self.assertEqual(datetime.fromisoformat(saved['expires_at']) - datetime.fromisoformat(saved['saved_at']), timedelta(hours=24))
            self.assertEqual(self.service.client.calls, cloud_calls)
            self.assertEqual(client.get(PATH, params=DEMO).status_code, 400)
        reopened = CompanionService(Store(self.path), FakeClient)
        self.addCleanup(reopened.close)
        with TestClient(create_app(reopened)) as client:
            self.assertEqual(client.get(PATH, params=DEMO).json()['drafts'], [])
            reopened.connect('synthetic-key', 'synthetic-secret')
            self.assertEqual(client.get(PATH, params=CLOUD).json(), doc)

    def test_stale_editor_cannot_replace_or_remove_another_edit(self):
        with TestClient(create_app(self.service)) as client:
            blank = client.get(PATH, params=DEMO).json()
            first = self.save(client, DEMO, blank['revision']).json()
            changed = self.save(client, DEMO, first['revision'], {**VALUES, 'action':'notify'}).json()
            self.assertEqual(self.save(client, DEMO, first['revision']).status_code, 400)
            remove = {**DEMO, 'error_code':9, 'expected_revision':first['revision']}
            self.assertEqual(client.post(PATH+'/remove', json=remove).status_code, 400)
            self.assertEqual(client.get(PATH, params=DEMO).json(), changed)
            result = client.post(PATH+'/remove', json={**remove, 'expected_revision':changed['revision']})
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.json()['drafts'], [])

    def test_rejects_motion_actions_bad_values_and_changed_target(self):
        with TestClient(create_app(self.service)) as client:
            blank = client.get(PATH, params=DEMO).json()
            for change in ({'action':'Start'}, {'error_code':0}, {'lifetime_hours':True}, {'lifetime_hours':169},
                           {'minimum_battery_percent':101}, {'enabled':True}, {'url':'https://example.test'}):
                with self.subTest(change=change):
                    self.assertEqual(self.save(client, DEMO, blank['revision'], {**VALUES, **change}).status_code, 422)
            wrong = {**DEMO, 'expected_mower_id':'other-mower'}
            self.assertEqual(self.save(client, wrong, blank['revision']).status_code, 400)
            self.assertEqual(client.get(PATH, params=DEMO).json(), blank)

    def test_zero_code_can_save_a_stopped_notice(self):
        with TestClient(create_app(self.service)) as client:
            blank = client.get(PATH, params=DEMO).json()
            notice = {**VALUES, 'error_code':0, 'action':'notify'}
            response = self.save(client, DEMO, blank['revision'], notice)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()['drafts'][0]['error_code'], 0)
