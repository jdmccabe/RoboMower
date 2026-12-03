"""Complete owner pipeline with the cache-aware file guard; fake radio only."""
from unittest.mock import patch
import unittest
import native_log_reconnect_host as h
import test_native_log_reconnect_host as original
from owner_package_cache import CachedPackageFiles,transfer
from test_owner_package_cache import Peer
import native_log_client_package as installed

class MixedRadio(original.Radio):
    all_cached=False;corrupt=False
    def __init__(self,target,**kwargs):
        super().__init__(target,**kwargs);self.native_files=Peer(fault=kwargs.get('fault'))
        items=list(target['files'].items());self.native_files.data.update(items if self.all_cached else items[2:])
        if self.corrupt:
            name=items[-1][0];self.native_files.data[name]=b'X'*len(items[-1][1])

class CachedOwnerPipeline(original.HttpOwnerInstallerChecks):
    def setUp(self):
        for name,value in [('FixedPackageFiles',CachedPackageFiles),('transfer',transfer)]:
            change=patch.object(h.install,name,value);change.start();self.addCleanup(change.stop)
    async def test_shared_baseline_restore_is_reused_and_signed_stage_runs_once(self):
        with patch.object(original.legacy,'Radio',MixedRadio):
            session,radio,record=await self.run_program(original.target())
        self.assertNotIn('failure',record)
        self.assertEqual(len(session.files.created),2);self.assertEqual(len(session.files.cached&session.files.verified),2)
        self.assertEqual(radio.operations[h.install.STAGE],1);self.assertEqual(radio.operations[h.install.owner.CYCLE],1)
        self.assertEqual(radio.native_files.data,original.target()['files'])
        self.assertEqual(installed.assets('restore')['payload'],h.package.assets('restore')['payload'])
    async def test_corrupt_retained_signature_stops_before_creating_or_staging_anything(self):
        class Corrupt(MixedRadio):corrupt=True
        with patch.object(original.legacy,'Radio',Corrupt):
            session,radio,record=await self.run_program(original.target())
        self.assertIn('failure',record);self.assertTrue(session.login_attempted)
        self.assertFalse(session.files.created or session.stage_sent or session.cycle_sent)
        self.assertEqual(radio.operations[(4826,5)],0)
    async def test_all_cached_still_requires_owner_login_and_verification_before_one_stage(self):
        class Full(MixedRadio):all_cached=True
        with patch.object(original.legacy,'Radio',Full):
            session,radio,record=await self.run_program(original.target())
        self.assertNotIn('failure',record);self.assertTrue(session.operator_verified)
        self.assertEqual(session.files.verified,set(session.files.files));self.assertFalse(session.files.created)
        self.assertEqual(radio.operations[(4826,5)],0);self.assertEqual(radio.operations[h.install.STAGE],1)

if __name__=='__main__':unittest.main()
