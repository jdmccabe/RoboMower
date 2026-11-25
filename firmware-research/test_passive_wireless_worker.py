"""Offline fixed-source, no-host-probe, one-shot and retirement gates."""
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch,AsyncMock
import passive_wireless_worker as host
import ram_worker_package as package

def readbacks(spec):
    return [{'name':n,'bytes':len(d),'sha256':package.sha(d)} for n,d in spec['files'].items()]

class Gates(unittest.TestCase):
    def test_default_and_no_readiness_never_check_usb(self):
        with patch.object(host,'preparation',return_value={}),patch.object(host.startup,'pico_absent',side_effect=AssertionError('USB inventory')):
            self.assertEqual(host.main([]),0)
            with self.assertRaises(RuntimeError):host.main(['--execute'])
    def test_missing_or_changed_source_readback_is_rejected(self):
        spec=package.bundle('diagnostic');good=readbacks(spec);host.verified_sources({'file_readbacks':good},spec)
        for items in ([],good[:1],[dict(good[0],sha256='changed'),good[1]]):
            with self.assertRaises(RuntimeError):host.verified_sources({'file_readbacks':items},spec)

class Activation(unittest.IsolatedAsyncioTestCase):
    async def test_no_pc_probe_confirmation_is_mandatory(self):
        class Session:spec=package.bundle('diagnostic')
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(RuntimeError):await host.activate_once(Session(),Path(tmp),{'file_readbacks':readbacks(Session.spec)},lambda:None)
    async def test_stage_ack_loss_never_sends_restart(self):
        class Session:
            spec=package.bundle('diagnostic')
            async def rpc(self,*args):raise TimeoutError('lost acknowledgement')
        with tempfile.TemporaryDirectory() as tmp:
            run=Path(tmp);r={'file_readbacks':readbacks(Session.spec),'usb_probe_absent':True}
            with patch.object(host,'PRIVATE',run),patch.object(host,'send_restart_once',new=AsyncMock()) as restart:
                with self.assertRaises(TimeoutError):await host.activate_once(Session(),run,r,lambda:None)
                restart.assert_not_awaited();self.assertTrue(host.claim('diagnostic').exists())
    async def test_unobserved_stage_uses_exact_filename_and_one_restart(self):
        class Session:
            spec=package.bundle('diagnostic')
            async def rpc(self,major,minor,data):
                assert (major,minor)==(4842,1) and data==self.spec['name'].encode().ljust(196,b'\0')
                return 0,b''
        with tempfile.TemporaryDirectory() as tmp:
            run=Path(tmp);r={'file_readbacks':readbacks(Session.spec),'usb_probe_absent':True}
            with patch.object(host,'PRIVATE',run),patch.object(host,'send_restart_once',new=AsyncMock()) as restart:
                await host.activate_once(Session(),run,r,lambda:None)
                restart.assert_awaited_once();self.assertTrue(r['stage_acknowledged'])
                with self.assertRaises(RuntimeError):await host.activate_once(Session(),run,r,lambda:None)
                self.assertEqual(restart.await_count,1)
    async def test_no_stage_retirement_when_startup_or_ownership_unknown(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(host.BleakScanner,'find_device_by_address',new=AsyncMock(side_effect=AssertionError('BLE access'))):
            for record in ({},{'stage_acknowledged':True,'restart_transmission_begun':True,'stable_version_checks':12,'main_startup_markers':[{},{}]}):
                with self.assertRaises(RuntimeError):await host.retire_owned_stage(Path(tmp),package.bundle('diagnostic'),record,lambda:None)

if __name__=='__main__':unittest.main(verbosity=2)
