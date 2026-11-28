"""Existing owner transaction against fake BLE, bound to the inventory pair."""
import asyncio
from types import SimpleNamespace
import unittest
import logging_socket_inventory_host as host

SERVICES=SimpleNamespace(get_characteristic=lambda _:SimpleNamespace(properties=['write']))
legacy=host.package.isolated('test_native_delivery_install')
legacy.install=SimpleNamespace(**vars(host.install))
base_radio=legacy.Radio

def target():
    item=host.package.assets('diagnostic');files={}
    for mode in ('diagnostic','restore'):
        asset=host.package.assets(mode);files[asset['name']]=asset['payload']
        files[asset['name'][:-4]+'.sig']=bytes(256) # Fake peer only, not signature proof.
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

class InventoryInstallerChecks(legacy.InstallerTests):
    loop_factory=asyncio.SelectorEventLoop

class BindingChecks(unittest.TestCase):
    def test_only_fixed_pair_retained_transfer_and_helper_are_bound(self):
        self.assertIs(host.install.package,host.release)
        self.assertIs(host.install.transfer,host.retained.transfer)
        self.assertEqual(host.host.__file__,host.__file__)
        self.assertEqual(host.update.PRIVATE,host.package.PRIVATE)
        adapter=host.package.pair.status
        self.assertEqual(adapter.SOURCE,host.package.trace.template.SOURCE)
        self.assertIs(adapter.candidate,host.package.trace.candidate)

if __name__=='__main__':unittest.main(verbosity=2)
