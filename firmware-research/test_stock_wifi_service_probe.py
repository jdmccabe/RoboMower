"""Fixture database/client/process only; never opens the owner's DB or mower."""
from contextlib import ExitStack, closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

import stock_wifi_service_probe as host


NETWORK = {'bind': '192.168.20.2', 'client_ip': '192.168.20.3', 'port': 50000}
FLAGS = ['--owner-ready', '--assembled-safe-space', '--pico-detached']


class Fixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=host.PRIVATE)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        for name, value in (('PRIVATE', self.root), ('PLAN', self.root/'plan.json'),
                            ('PLAN_DIGEST', self.root/'plan.sha256'), ('CLAIM', self.root/'attempt.json')):
            self.stack.enter_context(patch.object(host, name, value))
        proof = self.root/'proof.json'
        proof.write_text(json.dumps({'source_sha256': {}}))
        self.stack.enter_context(patch.object(host, 'PROOFS', (proof.relative_to(host.ROOT.parent).as_posix(),)))


class AdmissionTests(Fixture):
    def prepare(self):
        return host.main(['--prepare', '--bind', NETWORK['bind'], '--client-ip', NETWORK['client_ip'], '--port', '50000'])

    def test_default_and_missing_ready_flags_never_enter_live_code(self):
        with patch.object(host, 'execute', side_effect=AssertionError('Unexpected native action')):
            self.assertEqual(host.main([]), 0)
            with self.assertRaisesRegex(RuntimeError, 'readiness'):
                host.main(['--execute'])
        self.assertFalse(host.CLAIM.exists())

    def test_prepare_is_exclusive_and_network_digest_detects_edits(self):
        self.assertEqual(self.prepare(), 0)
        self.assertEqual(host.PLAN_DIGEST.read_text().strip(), host.digest(host.PLAN))
        with self.assertRaises(FileExistsError):
            self.prepare()
        record = json.loads(host.PLAN.read_text())
        record['network']['port'] = 50001
        host.PLAN.write_text(json.dumps(record))
        with patch.object(host, 'execute', side_effect=AssertionError('Edited plan entered native work')):
            with self.assertRaisesRegex(RuntimeError, 'plan changed'):
                host.main(['--execute', *FLAGS])

    def test_execution_uses_only_the_prepared_network(self):
        self.prepare()
        execute = Mock()
        with patch.object(host, 'execute', execute):
            self.assertEqual(host.main(['--execute', *FLAGS]), 0)
            execute.assert_called_once()
            self.assertEqual(execute.call_args.args[0]['network'], NETWORK)
            with self.assertRaisesRegex(RuntimeError, 'sealed network'):
                host.main(['--execute', *FLAGS, '--port', '50001'])

    def test_shared_lease_precedes_exclusive_claim_and_claim_cannot_replay(self):
        self.prepare()
        spec = json.loads(host.PLAN.read_text())
        gate = Mock()
        gate.__enter__ = Mock(return_value=gate)
        gate.__exit__ = Mock(return_value=False)
        def no_live(coroutine):
            coroutine.close()
        with patch.object(host, 'PYTHON', Path(sys.executable)), patch.object(host, 'NativeOperationGate', return_value=gate), \
             patch.object(host.asyncio, 'run', side_effect=no_live):
            host.execute(spec)
            self.assertTrue(host.CLAIM.exists())
            gate.__enter__.assert_called_once()
            with self.assertRaises(FileExistsError):
                host.execute(spec)
        host.CLAIM.unlink()
        gate.__enter__.side_effect = RuntimeError('Native resource busy')
        with patch.object(host, 'PYTHON', Path(sys.executable)), patch.object(host, 'NativeOperationGate', return_value=gate):
            with self.assertRaisesRegex(RuntimeError, 'resource busy'):
                host.execute(spec)
        self.assertFalse(host.CLAIM.exists())

    def test_read_only_job_gate_handles_legacy_schema_and_all_busy_states(self):
        path = self.root/'fixture.sqlite3'
        with closing(sqlite3.connect(path)) as db, db:
            db.execute('CREATE TABLE legacy(value TEXT)')
        before = sha256(path.read_bytes()).hexdigest()
        self.assertFalse(host.ReadOnlyJobs(path).busy())
        self.assertEqual(before, sha256(path.read_bytes()).hexdigest())
        with closing(sqlite3.connect(path)) as db, db:
            db.execute('CREATE TABLE firmware_jobs(id TEXT,status TEXT)')
            db.execute("INSERT INTO firmware_jobs VALUES('one','reserved')")
        for status in ('reserved', 'running', 'uncertain', 'verified'):
            with closing(sqlite3.connect(path)) as db, db:
                db.execute('UPDATE firmware_jobs SET status=?', (status,))
            before = sha256(path.read_bytes()).hexdigest()
            self.assertEqual(host.ReadOnlyJobs(path).busy(), status != 'verified')
            self.assertEqual(before, sha256(path.read_bytes()).hexdigest())

    def test_plan_change_at_lease_acquisition_cannot_create_an_attempt(self):
        self.prepare()
        spec = json.loads(host.PLAN.read_text())
        gate = Mock()
        def changed():
            host.PLAN.write_text('{}')
            return gate
        gate.__enter__ = Mock(side_effect=changed)
        gate.__exit__ = Mock(return_value=False)
        with patch.object(host, 'PYTHON', Path(sys.executable)), patch.object(host, 'NativeOperationGate', return_value=gate):
            with self.assertRaisesRegex(RuntimeError, 'plan changed'):
                host.execute(spec)
        self.assertFalse(host.CLAIM.exists())


class ProbeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=host.PRIVATE)
        self.addCleanup(self.temp.cleanup)
        self.run = Path(self.temp.name)
        self.events = []

    def dependencies(self, *, fail_preflight=False, fail_firewall=False, cancel=False):
        events = self.events
        client = Mock(start_notify=AsyncMock(), stop_notify=AsyncMock())
        context = Mock(__aenter__=AsyncMock(return_value=client), __aexit__=AsyncMock(return_value=False))
        session = Mock(receive=Mock(), read_status=AsyncMock(), close_link=AsyncMock())
        async def verify(*_):
            events.append('verified-before-firewall')
            if fail_preflight:
                raise RuntimeError('Wrong candidate image')
        async def start():
            events.append('firewall')
            if fail_firewall:
                raise RuntimeError('Firewall denied')
        async def close():
            events.append('firewall-removed')
        firewall = Mock(start=AsyncMock(side_effect=start), close=AsyncMock(side_effect=close))
        async def connection(_session, _key, _observer, result, _persist):
            events.append('transaction')
            if cancel:
                raise __import__('asyncio').CancelledError()
            result['status'] = 'SERVICE_WIFI_CONNECTION_VERIFIED_CLEAN'
        stack = ExitStack()
        self.addCleanup(stack.close)
        for name, value in (('address', Mock(return_value='00:00:00:00:00:01')), ('BleakClient', Mock(return_value=context)),
                            ('ConnectionSession', Mock(return_value=session)), ('verify', AsyncMock(side_effect=verify)),
                            ('ScopedFirewall', Mock(return_value=firewall)), ('VersionObserver', Mock()),
                            ('service_key', Mock(return_value=object())), ('check_connection', AsyncMock(side_effect=connection))):
            stack.enter_context(patch.object(host, name, value))
        # Link setup delay only; all transport/process objects above are fake.
        stack.enter_context(patch.object(host.asyncio, 'sleep', AsyncMock()))
        return session, firewall

    async def test_image_gate_precedes_firewall_and_transaction(self):
        self.dependencies()
        record = {}
        await host.probe(self.run, {'network': NETWORK}, record)
        self.assertEqual(self.events, ['verified-before-firewall', 'firewall', 'transaction', 'firewall-removed'])
        self.assertEqual(record['status'], 'SERVICE_VERSION_PROBE_VERIFIED_CLEAN')

    async def test_failed_preflight_or_firewall_never_enters_transaction(self):
        for phase in ('preflight', 'firewall'):
            with self.subTest(phase=phase):
                # Each instance owns its separate directory and fake actions.
                self.events.clear()
                self.dependencies(fail_preflight=phase == 'preflight', fail_firewall=phase == 'firewall')
                record = {}
                with self.assertRaises(RuntimeError):
                    await host.probe(self.run, {'network': NETWORK}, record)
                self.assertNotIn('transaction', self.events)
                self.assertEqual(self.events[-1], 'firewall-removed')
                self.assertEqual(record['status'], 'SERVICE_VERSION_PROBE_FAILED_CLEAN')

    async def test_cancelled_transaction_still_closes_firewall_and_link(self):
        session, firewall = self.dependencies(cancel=True)
        record = {}
        with self.assertRaises(__import__('asyncio').CancelledError):
            await host.probe(self.run, {'network': NETWORK}, record)
        self.assertEqual(record['status'], 'SERVICE_VERSION_PROBE_CANCELLED_CLEAN')
        session.close_link.assert_awaited_once()
        firewall.close.assert_awaited_once()


class FirewallTests(unittest.IsolatedAsyncioTestCase):
    async def test_scoped_helper_is_hidden_and_removal_requires_its_receipt(self):
        with tempfile.TemporaryDirectory(dir=host.PRIVATE) as temporary:
            run = Path(temporary)/'firewall'
            helper = host.ScopedFirewall(run, NETWORK)
            process = Mock(poll=Mock(return_value=None))
            def launch(*args, **kwargs):
                (run/'firewall-state.json').write_text(json.dumps({'phase': 'ready'}))
                self.assertIn('-WindowStyle Hidden', args[0][-1])
                self.assertIn('allow_wifi_transport.ps1', args[0][-1])
                return process
            async def removed(_):
                if (run/'stop-firewall').exists():
                    (run/'firewall-state.json').write_text(json.dumps({'phase': 'removed'}))
            with patch.object(host.subprocess, 'Popen', side_effect=launch), patch.object(host.asyncio, 'sleep', side_effect=removed):
                await helper.start()
                await helper.close()
            self.assertEqual(json.loads((run/'test-config.json').read_text()), {'mode': 'private-lan', **NETWORK})
            self.assertTrue((run/'stop-firewall').exists())


if __name__ == '__main__':
    unittest.main(verbosity=2)
