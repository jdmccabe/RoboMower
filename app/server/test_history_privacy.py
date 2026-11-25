from datetime import datetime,timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from .store import Store
from .history_privacy import HistoryPrivacy
from .test_activity import sample
from .activity import ActivityLog

NOW=datetime(2026,11,3,16,tzinfo=timezone.utc)
class PrivacyTests(unittest.TestCase):
    def setUp(self):
        root=Path(__file__).resolve().parents[1]/'private/test-workspaces';root.mkdir(parents=True,exist_ok=True)
        self.temp=tempfile.TemporaryDirectory(dir=root);self.addCleanup(self.temp.cleanup)
        self.store=Store(Path(self.temp.name)/'data.sqlite3');self.privacy=HistoryPrivacy(self.store)
        for source,mid in (('cloud','fixture'),('demo','fixture'),('cloud','other')):
            row=sample();row.update(source=source,positions=[{'latitude':45.1,'longitude':-90.2}]);row['mower']['id']=mid;self.store.append(row)

    def test_position_redaction_preserves_status_time_and_other_workspaces(self):
        before=self.store.recent('cloud','fixture')[0]
        plan=self.privacy.preview('cloud','fixture','redact_positions',0,now=NOW)
        self.assertEqual(plan['affected_records'],1)
        result=self.privacy.apply('cloud','fixture',plan['operation'],plan['cutoff'],plan['preview_hash'],now=NOW)
        after=self.store.recent('cloud','fixture')[0]
        self.assertEqual(result['changed_records'],1);self.assertEqual(after['positions'],[])
        self.assertEqual(after['status'],before['status']);self.assertEqual(after['observed_at'],before['observed_at'])
        self.assertEqual(len(self.store.recent('demo','fixture')[0]['positions']),1)
        self.assertEqual(len(self.store.recent('cloud','other')[0]['positions']),1)

    def test_stale_preview_cannot_delete_a_changed_selection(self):
        plan=self.privacy.preview('cloud','fixture','delete_observations',0,now=NOW)
        self.store.append(sample(60))
        with self.assertRaisesRegex(ValueError,'changed'):self.privacy.apply('cloud','fixture',plan['operation'],plan['cutoff'],plan['preview_hash'],now=NOW)
        self.assertEqual(self.store.count('cloud','fixture'),2)

    def test_bounded_cleanup_keeps_nonce_ledger_and_observation_cursor(self):
        log=ActivityLog(self.store);log.observe(sample());log.observe(sample(60,error_code=25))
        command={'id':'11111111-1111-4111-8111-111111111111','mower_id':'fixture','kind':'Pause','params':{},'created_at':sample()['observed_at'],'status':'accepted'}
        self.assertTrue(self.store.claim_command(command)[0])
        plan=self.privacy.preview('cloud','fixture','delete_events',0,now=NOW)
        self.privacy.apply('cloud','fixture',plan['operation'],plan['cutoff'],plan['preview_hash'],now=NOW)
        log.observe(sample(120,error_code=25))
        self.assertEqual(log.list('cloud','fixture')['events'],[])
        self.assertFalse(self.store.claim_command(command)[0])
        for seconds in (60,120):self.store.append(sample(seconds))
        with patch('app.server.history_privacy.MAX_ROWS',2):
            plan=self.privacy.preview('cloud','fixture','delete_observations',0,now=NOW)
            self.assertEqual(plan['affected_records'],2);self.assertTrue(plan['truncated'])
            self.privacy.apply('cloud','fixture',plan['operation'],plan['cutoff'],plan['preview_hash'],now=NOW)
        self.assertEqual(self.store.count('cloud','fixture'),1)

    def test_unlisted_operation_or_invalid_cutoff_is_rejected(self):
        with self.assertRaises(ValueError):self.privacy.preview('cloud','fixture','delete_commands',0,now=NOW)
        with self.assertRaises(ValueError):self.privacy.apply('cloud','fixture','delete_observations','bad','f'*64,now=NOW)
        self.assertEqual(self.store.count('cloud','fixture'),1)

if __name__=='__main__':unittest.main()
