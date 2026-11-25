import unittest
import inspect
import tempfile
import textwrap
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import logging_collector_execute as h
import native_autofota_install as prior

fixture = prior.isolated('test_cached_radio_install.py', '_logging_collector_physical_fixture')
fixture.h = h.host
# The waited adapter adds a reply-wait subclass above ClaimedSession. Patch
# below the claim method, so the original ordering assertion still executes.
method = 'test_service_authentication_claim_precedes_challenge_and_counters_stay_current'
source = textwrap.dedent(inspect.getsource(getattr(fixture.Lifecycle, method)))
anchor = 'parent=type(session).__bases__[0]'
assert source.count(anchor) == 1
source = source.replace(anchor, "parent=next(c for c in type(session).__mro__ if c.__name__=='ClaimedSession').__bases__[0]")
namespace = dict(vars(fixture))
exec(compile(source, __file__ + ':waited_claim_fixture', 'exec'), namespace)


class Lifecycle(fixture.Lifecycle):
    test_service_authentication_claim_precedes_challenge_and_counters_stay_current = namespace[method]

    async def test_normal_unsent_or_retirement_session_closes_logical_link(self):
        with tempfile.TemporaryDirectory() as directory:
            _, kernel = h.host.adapter(Path(directory), dict(mode='diagnostic'))
            for stage, reset in ((False, True), (True, False)):
                session = SimpleNamespace(stage_sent=stage, close_link=AsyncMock(),
                                          service=AsyncMock(return_value=b'\0'))
                client = SimpleNamespace(stop_notify=AsyncMock())
                record = dict(restart_transmission_begun=reset)
                await kernel.startup.close(client, session, record)
                session.close_link.assert_awaited_once()
                session.service.assert_awaited_once_with(4664, 0)
                self.assertEqual(record['last_closed_login_level'], '00')
            session = SimpleNamespace(stage_sent=False, close_link=AsyncMock(),
                                      service=AsyncMock(return_value=b'\2'))
            with self.assertRaises(RuntimeError):
                await kernel.startup.close(client, session, {})
            session.close_link.assert_not_awaited()


class Scope(unittest.TestCase):
    def test_default_does_not_contact_hardware(self):
        with patch.object(h.host.physical.read, 'BleakClient', side_effect=AssertionError('Hardware')):
            self.assertEqual(h.main([]), 0)

    def test_exact_pair_new_claims_strict_startup_and_close_witness(self):
        runner, kernel = h.host.adapter(h.host.PRIVATE, dict(mode='diagnostic'))
        self.assertEqual(runner.claim('diagnostic').parent, h.host.PRIVATE)
        self.assertNotEqual(runner.claim('diagnostic'), h.install.host.adapter().claim('diagnostic'))
        self.assertFalse(kernel.config_cycle.accepted(dict(kind='UNEXPLAINED_STARTUP_SEQUENCE')))
        self.assertEqual(runner.bundle('diagnostic', signed=True)['before_sha'], h.install.BASE_SHA)
        self.assertIn('last_closed_login_level', kernel.startup.close.__code__.co_consts)
