"""PIN-off persistence scope and pre-authentication refusal, no hardware."""
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock,patch
import pin_off_restart_control as h
import test_service_login_diagnostic as login_fixture

class Scope(unittest.TestCase):
    def test_uses_distinct_claims_without_writing_pin_policy(self):
        import physical_restart_control as old
        self.assertIs(h.driver.REQUIRED_PIN,False)
        for a,b in ((h.driver.AUTH_CLAIM,old.AUTH_CLAIM),(h.driver.RESET_CLAIM,old.RESET_CLAIM),
                    (h.driver.OBS_CLAIM,old.OBS_CLAIM)):
            self.assertNotEqual(a,b)
        self.assertIsNone(old.REQUIRED_PIN)

    def test_default_is_offline(self):
        with patch.object(h.driver.read,'BleakClient',side_effect=AssertionError('Hardware')):
            self.assertEqual(h.main([]),0)

class Admission(unittest.IsolatedAsyncioTestCase):
    async def test_on_policy_stops_before_fingerprints_claim_challenge_or_signature(self):
        session=SimpleNamespace(read_status=AsyncMock(),battery_ready=AsyncMock(return_value=True),
            service=AsyncMock(side_effect=AssertionError('Authentication not permitted')))
        login=h.driver.login
        with patch.object(login,'matching_key',return_value=None),patch.object(login.trace.early,'identity',return_value=None), \
             patch.object(login.read,'keep_awake',return_value=None), \
             patch.object(login.read,'status_snapshot',return_value=login_fixture.Lifecycle().snapshot()), \
             patch.object(login.read.verifier,'read_fingerprint',side_effect=AssertionError('No further admission')), \
             patch.object(login.trace,'durable_claim',side_effect=AssertionError('No claim')):
            with self.assertRaises(RuntimeError):
                await login.authenticate_fixed(session,Path('.'),{'blocks':[]},lambda:None,b'',object(),
                    claim=Path('unused'),plan_digest='fixture',required_pin=False)
        session.service.assert_not_awaited()

if __name__=='__main__':unittest.main(verbosity=2)
