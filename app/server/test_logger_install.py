"""Exercise the real app route with a temporary journal and a fake launcher."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4
from fastapi.testclient import TestClient

from .logger_install import SPEC
from .main import create_app
from .service import CompanionService
from .store import Store
from .test_map_location_service import Client
from .test_map_locations import MID, SERIAL
from .validation import fingerprint


class LoggerApiTest(unittest.TestCase):
    def test_review_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            store=Store(Path(tmp)/'observations.sqlite3')
            service=CompanionService(store,Client)
            now=datetime.now(timezone.utc)
            job=dict(id=str(uuid4()),operation='logger',mode='diagnostic',mower_id=MID,serial_number=SERIAL,
                     contract_sha256=fingerprint(SPEC),expected_before_sha256=SPEC['before_sha256'],
                     expected_after_sha256=SPEC['after_sha256'],preflight_sha256='a'*64,
                     created_at=now.isoformat(),review_expires_at=(now+timedelta(minutes=15)).isoformat(),
                     status='review',revision=0,worker_attempts=0,worker_pid=None,phase=None,steps={},last_error=None)
            with store.connect() as db:
                db.execute('INSERT INTO firmware_jobs(id,mower_id,status,revision,created_at,payload) VALUES(?,?,?,?,?,?)',
                           (job['id'],MID,'review',0,job['created_at'],json.dumps(job)))
            launcher=service.firmware_launcher
            endpoint='/api/firmware-jobs/start-logger'
            body=dict(expected_mower_id=MID,job_id=job['id'],expected_revision=0,safe_space=True,
                      pico_detached=True,keep_stopped=True,pin='0427')
            try:
                with (TestClient(create_app(service)) as client,
                      patch.object(launcher,'configured',return_value=True),
                      patch.object(launcher,'launch_logger') as start):
                    client.post('/api/connect',json={'key':'fixture','secret':'fixture'})
                    service.vault.forget()
                    for change in (dict(pin='abc'),dict(safe_space=False),dict(pico_detached=False),
                                   dict(keep_stopped=False),dict(expected_mower_id='wrong'),dict(expected_revision=1)):
                        self.assertEqual(client.post(endpoint,json={**body,**change}).status_code,400)
                    start.assert_not_called()
                    for _ in range(2):
                        response=client.post(endpoint,json=body)
                        self.assertEqual(response.status_code,202,response.text)
                        self.assertEqual(response.json()['jobs'][0]['status'],'reserved')
                        self.assertNotIn('"pin"',response.text)
                        self.assertNotIn('lease_sha256',response.text)
                    start.assert_called_once()
                    self.assertEqual(start.call_args.args[2],body['pin'])
                    with store.connect() as db:
                        saved=json.loads(db.execute('SELECT payload FROM firmware_jobs').fetchone()[0])
                        self.assertNotIn('pin',saved)
                        self.assertEqual(saved['worker_attempts'],1)
            finally:
                service.close()
