"""Complete fixed7/23 owner transaction under fake BLE; no mower access."""
import asyncio
from types import SimpleNamespace
import unittest
import http_native_host as host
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
    def __init__(self,item,**options):
        super().__init__(item,**options)
        name=host.package.assets('restore')['name']
        for n in (name,name[:-4]+'.sig'):self.native_files.data[n]=bytearray(item['files'][n])
class Session(host.host.PacedInstallSession):
    def __init__(self,client,item,**options):
        super().__init__(client if client is not None else SimpleNamespace(services=SERVICES),item,**options)
legacy.Radio,legacy.item,legacy.install.InstallSession=Radio,target,Session
class HttpOwnerInstallerChecks(legacy.InstallerTests):
    loop_factory=asyncio.SelectorEventLoop
class HttpBindingChecks(unittest.TestCase):
    def test_retained_restore_is_exact7_23_and_both_host_layers_share_one_pipeline(self):
        self.assertEqual(host.package.assets('restore')['after_sha256'],host.package.patch.BASE_SHA)
        self.assertIs(host.install.transfer,host.retained.transfer)
        self.assertIs(host.install.package,host.release)
        self.assertEqual(host.update.__file__,host.__file__)
    def test_status_schema_is_fixed_and_rejects_invalid_bounds(self):
        import struct
        values=[64,0x31544852,1]+[0]*14
        self.assertEqual(host.decode(struct.pack('<17I',*values))['cycle'],0)
        values[3]=7
        with self.assertRaises(ValueError):host.decode(struct.pack('<17I',*values))
if __name__=='__main__':unittest.main(verbosity=2)
