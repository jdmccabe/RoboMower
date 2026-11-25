"""Check recovery admission, active-image transfer and four-byte padding evidence."""
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

import collector_record_recovery_trial as recovery
from test_collector_diagnostics import BASE
from test_collector_record_cas import records, settings


fixture = recovery.isolated('test_collector_record_transaction.py', 'recovery_transaction_fixture')
fixture.trial = recovery.make_trial()
fixture.phase = fixture.trial.transaction


class RecoveryTransactionHost(fixture.RecordTransactionTests):
    pass


class RecoveryAdmission(unittest.IsolatedAsyncioTestCase):
    def test_active_witness_and_only_rollback_admitted(self):
        receipt = recovery.reviewed()
        self.assertTrue(receipt['mutation_acknowledged'] and receipt['restart_frame_transmitted'])
        trial = recovery.make_trial()
        self.assertEqual(trial.phase_receipt('apply'), receipt)
        with self.assertRaisesRegex(RuntimeError, 'only the owned rollback'):
            trial.run_phase('apply', None)
        with patch.object(trial, 'verify_phase', side_effect=RuntimeError('Verified rollback required')):
            with self.assertRaisesRegex(RuntimeError, 'Verified rollback required'):
                trial.admit_firmware_restore([])

    async def test_upload_fingerprints_exact_active_image_before_transfer(self):
        trial = recovery.make_trial()
        spec = trial.adapter().bundle('diagnostic')
        self.assertEqual(recovery.sha(spec['before']), recovery.patch.SOURCE_SHA)
        self.assertNotEqual(spec['before'], BASE)
        kernel = SimpleNamespace(fingerprint_image=AsyncMock())
        runner = SimpleNamespace(access=SimpleNamespace(current=object()), bundle=Mock(return_value=spec),
                                 make_kernel=Mock(return_value=kernel))
        access = recovery.ActiveImageAccess(runner)
        session, record, persist = object(), {}, Mock()
        await access.image_check(session, record, 'before_blocks', persist)
        kernel.fingerprint_image.assert_awaited_once_with(session, spec['before'], record, 'before_blocks', persist)
        self.assertIs(access.current, runner.access.current)

    async def test_trailing_byte_is_preserved_in_cache_and_ignored_after_restart(self):
        original = records(bytes(settings.SettingsFixture(BASE).settings))
        mower = fixture.SimulatedMower(original)
        mower.cached[8] = original[8][:-1] + b'\xa5'
        receipt = {}
        await recovery.read_exact(mower, original, receipt, 'before_records', lambda: None)
        await recovery.read_exact(mower, original, receipt, 'cache_after_records', lambda: None)
        mower.cached[8] = original[8][:-1] + b'\x5a'
        with self.assertRaisesRegex(RuntimeError, 'Padding changed during the cache operation'):
            await recovery.read_exact(mower, original, receipt, 'cache_after_records', lambda: None)
        await recovery.read_exact(mower, original, receipt, 'durable_after_records', lambda: None)
        self.assertTrue(all(row['matches'] for row in receipt['durable_after_records']))
        self.assertNotEqual(receipt['before_records'][8]['padding_sha256'], receipt['durable_after_records'][8]['padding_sha256'])
