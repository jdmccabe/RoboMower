"""Cached-pair admission and transport handoff; no mower or network."""
import json
from pathlib import Path
import struct
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock,patch

import cached_radio_install as h


class Scope(unittest.TestCase):
    def test_sealed_qualification_survives_json_tuple_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            run=Path(directory);plan=run/'plan.json';proof=run/'pin.json'
            qualification={'sectors':(5,23)}
            plan.write_text(json.dumps({'sources':{},'proofs':{},'fixed_qualification':qualification}))
            proof.write_text(json.dumps({'status':'PIN_OFF_NORMAL_STARTUP_AND_EXACT_BASELINE_VERIFIED',
                'pin_off_persisted':True,'startup_classification':{'kind':'SINGLE_MAIN_START'}}))
            with patch.object(h,'PLAN',plan),patch.object(h,'PIN_PROOF',proof),patch.object(h,'sources',return_value=()), \
                 patch.object(h.fixed,'seal_data',return_value=qualification):
                h.preparation()

    def test_default_does_not_contact_hardware(self):
        with patch.object(h.physical.read,'BleakClient',side_effect=AssertionError('Hardware')):
            self.assertEqual(h.main([]),0)

    def test_cached_bytes_and_new_stage_claims(self):
        runner,kernel=h.adapter(Path('.'),{'mode':'diagnostic'})
        self.assertEqual(kernel.PRIVATE,h.PRIVATE)
        for mode in h.fixed.SPECS:
            spec=runner.bundle(mode,signed=True)
            self.assertEqual((spec['name'],spec['before_sha'],spec['after_sha']),
                             (h.fixed.SPECS[mode][0],h.fixed.SPECS[mode][2],h.fixed.SPECS[mode][3]))
            self.assertEqual(runner.claim(mode).parent,h.PRIVATE)
            self.assertNotEqual(runner.claim(mode),h.fixed.adapter().claim(mode))
        self.assertFalse(kernel.config_cycle.accepted({'kind':'UNEXPLAINED_STARTUP_SEQUENCE'}))


class Lifecycle(unittest.IsolatedAsyncioTestCase):
    async def test_old_main_link_not_used_after_reset(self):
        _,kernel=h.adapter(Path('.'),{'mode':'diagnostic'})
        session=SimpleNamespace(stage_sent=True,close_link=AsyncMock(side_effect=AssertionError('Obsolete RPC')))
        client=SimpleNamespace(stop_notify=AsyncMock());record={'restart_transmission_begun':True}
        await kernel.startup.close(client,session,record)
        session.close_link.assert_not_awaited();client.stop_notify.assert_awaited_once()
        self.assertTrue(record['obsolete_main_link_not_reused'])

    async def test_normal_unsent_or_retirement_session_closes_logical_link(self):
        _,kernel=h.adapter(Path('.'),{'mode':'diagnostic'})
        for stage,reset in ((False,True),(True,False)):
            session=SimpleNamespace(stage_sent=stage,close_link=AsyncMock());client=SimpleNamespace(stop_notify=AsyncMock())
            await kernel.startup.close(client,session,{'restart_transmission_begun':reset})
            session.close_link.assert_awaited_once()

    async def test_observer_requires_its_own_current_success(self):
        with tempfile.TemporaryDirectory() as directory:
            run=Path(directory);(run/'files-before.json').write_text('[]')
            for missing in ('auth_counters_unchanged','public_state_and_pin_unchanged','last_physical_link_cleanup_verified'):
                record={'mode':'diagnostic'};_,kernel=h.adapter(run,record)
                flags={n:True for n in ('auth_counters_unchanged','public_state_and_pin_unchanged','last_physical_link_cleanup_verified') if n!=missing}
                async def observe(_run,current,_persist,image):current.update(flags)
                control=SimpleNamespace(observer=SimpleNamespace(),observe_fresh=observe)
                with patch.object(h,'isolated',return_value=control):
                    with self.assertRaises(RuntimeError):await kernel.startup.observe(run,10,record,lambda:None)

    async def test_service_authentication_claim_precedes_challenge_and_counters_stay_current(self):
        with tempfile.TemporaryDirectory() as directory:
            run=Path(directory);record={'mode':'diagnostic'};runner,kernel=h.adapter(run,record)
            plan=run/'plan.json';plan.write_text('{}')
            session=kernel.PassiveSession(object(),runner.bundle('diagnostic',signed=True))
            raw=struct.pack('<4I',5,5,5,5);session.service=AsyncMock(side_effect=[b'\0',raw,raw])
            parent=type(session).__bases__[0]
            async def authenticate(_self,_key):
                self.assertTrue((run/'prestage-authentication-attempt.json').exists())
            with patch.object(h,'PLAN',plan),patch.object(h.physical.login,'matching_key'),patch.object(parent,'authenticate_service',authenticate),patch.object(h,'save'):
                await session.authenticate_service(object())
            self.assertEqual(record['attempts_before'],[5,5,5,5])
            self.assertEqual(record['authenticated_phases'],['prestage'])

    async def test_unowned_service_role_cannot_authenticate(self):
        record={'mode':'diagnostic'};runner,kernel=h.adapter(Path('.'),record)
        session=kernel.PassiveSession(object(),runner.bundle('diagnostic',signed=True))
        session.service=AsyncMock(return_value=b'\2')
        with patch.object(h.physical.login,'matching_key'),patch.object(h.physical.trace,'durable_claim') as claim:
            with self.assertRaises(RuntimeError):await session.authenticate_service(object())
        claim.assert_not_called()


if __name__=='__main__':unittest.main()
