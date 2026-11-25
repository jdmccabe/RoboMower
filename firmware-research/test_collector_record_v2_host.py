"""Check corrected field matching and preserved mutation response evidence."""
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock

import collector_record_v2_trial as v2
from test_collector_diagnostics import BASE
from test_collector_record_cas import records, settings


fixture = v2.isolated('test_collector_record_transaction.py', 'corrected_transaction_fixture')
fixture.phase, fixture.trial = v2.transaction(), v2.make_trial()


class CorrectedTransactionHost(fixture.RecordTransactionTests):
    pass


class PaddedReceipts(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.original = records(bytes(settings.SettingsFixture(BASE).settings))

    async def test_accepts_only_observed_padding_drift_after_reboot(self):
        mower = fixture.SimulatedMower(self.original)
        mower.cached = [value[:1] + bytes([1, i, 3]) + value[4:] for i, value in enumerate(self.original)]
        r = {}
        await v2.read_exact(mower, self.original, r, 'durable_after_records', lambda: None)
        self.assertTrue(all(x['matches'] for x in r['durable_after_records']))
        self.assertNotEqual(r['durable_after_records'][8]['raw_sha256'], v2.sha(self.original[8]))
        mower.cached[8] = mower.cached[8][:-1] + b'\xff'
        with self.assertRaisesRegex(RuntimeError, 'Cached record differs at index 8'):
            await v2.read_exact(mower, self.original, r, 'durable_after_records', lambda: None)

    async def test_cache_phase_requires_same_padding_even_if_all_fields_match(self):
        mower = fixture.SimulatedMower(self.original)
        r = {}
        await v2.read_exact(mower, self.original, r, 'before_records', lambda: None)
        mower.cached[8] = mower.cached[8][:1] + b'\x01\x02\x03' + mower.cached[8][4:]
        with self.assertRaisesRegex(RuntimeError, 'Padding changed during the cache operation'):
            await v2.read_exact(mower, self.original, r, 'cache_after_records', lambda: None)

    async def test_captures_refused_mutation_reply_without_enabling_other_rpc(self):
        raw = b'\x07'
        session = SimpleNamespace(get=AsyncMock(return_value=(1, raw)))
        record = {}
        persist = Mock()
        v2.observe_mutation_reply(session, record, persist)
        self.assertEqual(await session.get(v2.patch.OP), (1, raw))
        self.assertEqual(record['mutation_reply'], dict(result=1, body_bytes=1, body_sha256=v2.sha(raw)))
        persist.assert_called_once_with()
        await session.get((5412, 0))
        persist.assert_called_once_with()
        self.assertNotEqual(v2.make_trial().adapter().bundle('diagnostic')['name'],
                            v2.first.adapter().bundle('diagnostic')['name'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
