"""Complete fixed7/23 owner transaction under fake BLE; no mower access."""
import asyncio
from types import SimpleNamespace
import unittest
import native_log_reconnect_host as host
SERVICES=SimpleNamespace(get_characteristic=lambda _:SimpleNamespace(properties=['write']))
legacy=host.package.isolated('test_native_delivery_install')
legacy.install=SimpleNamespace(**vars(host.install))
base_radio=legacy.Radio

def target():
    item=host.package.assets('diagnostic');files={}
    for mode in ('diagnostic','restore'):
        asset=host.package.assets(mode);files[asset['name']]=asset['payload']
        files[asset['name'][:-4]+'.sig']=bytes(256)  # Fake peer, never signature proof.
    return dict(**item,files=files)
class Radio(base_radio):
    services=SERVICES
class Session(host.host.PacedInstallSession):
    def __init__(self,client,item,**options):
        super().__init__(client if client is not None else SimpleNamespace(services=SERVICES),item,**options)
legacy.Radio,legacy.item,legacy.install.InstallSession=Radio,target,Session
class HttpOwnerInstallerChecks(legacy.InstallerTests):
    loop_factory=asyncio.SelectorEventLoop
    async def test_wrong_image_or_unsafe_state_prevents_owner_login_and_all_files(self):
        for key,value in [('battery',24),('driver',1),('state',6),('pin_required',2),('error',1)]:
            state=legacy.ready();state[key]=value
            session,radio,record=await self.run_program(target(),state=state)
            self.assertIn('failure',record,key)
            self.assertFalse(session.login_attempted or session.stage_sent or session.cycle_sent,key)
            self.assertFalse(set(radio.operations)&host.install.FS)
    async def test_pin_enabled_public_preflight_never_logs_in_or_writes(self):
        state=legacy.ready();state['pin_required']=1
        session,radio,record=await self.run_program(target(),state=state,pin=None)
        self.assertNotIn('failure',record)
        self.assertEqual(len(record['before_blocks']),128)
        self.assertFalse(session.login_attempted or session.stage_sent or session.cycle_sent)
        self.assertFalse(set(radio.operations)&host.install.FS)
    async def test_pin_enabled_update_still_requires_the_normal_owner_login(self):
        state=legacy.ready();state['pin_required']=1
        session,radio,record=await self.run_program(target(),state=state)
        self.assertNotIn('failure',record)
        self.assertTrue(session.login_attempted and session.operator_verified)
        self.assertEqual(radio.operations[host.install.STAGE],1)
        self.assertEqual(radio.operations[host.install.owner.CYCLE],1)

class HttpBindingChecks(unittest.TestCase):
    def test_retained_restore_is_exact7_23_and_both_host_layers_share_one_pipeline(self):
        self.assertEqual(host.package.assets('restore')['after_sha256'],host.package.patch.BASE_SHA)
        self.assertIs(host.install.transfer,host.transfer)
        self.assertIs(host.install.package,host.release)
        self.assertEqual(host.update.__file__,host.__file__)
    def test_pin_enabled_policy_preserves_the_exact_preference_and_other_gates(self):
        state=legacy.ready();state['pin_required']=1;before=dict(state)
        host.admit(state,0);self.assertEqual(state,before)
        state['pin_required']=2
        with self.assertRaises(RuntimeError):host.admit(state,0)
    def test_status_schema_is_fixed_and_rejects_invalid_bounds(self):
        import struct
        values=[64,0x31544852,2]+[0]*14
        self.assertEqual(host.decode(struct.pack('<17I',*values))['cycle'],0)
        values[3]=7
        with self.assertRaises(ValueError):host.decode(struct.pack('<17I',*values))
if __name__=='__main__':unittest.main(verbosity=2)
