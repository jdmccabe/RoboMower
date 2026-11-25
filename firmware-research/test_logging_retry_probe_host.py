"""Unchanged owner-PIN transaction against fake BLE, bound to the trace pair."""
import asyncio
from types import SimpleNamespace
import unittest
import logging_retry_probe_host as host

SERVICES=SimpleNamespace(get_characteristic=lambda _:SimpleNamespace(properties=['write']))
legacy=host.package.isolated('test_native_delivery_install')
legacy.install=SimpleNamespace(**vars(host.install))

class Session(host.host.PacedInstallSession):
    def __init__(self,client,item,**options):
        super().__init__(client if client is not None else SimpleNamespace(services=SERVICES),item,**options)

legacy.Radio.services=SERVICES
legacy.install.InstallSession=Session

def target():
    item=host.package.assets('diagnostic');files={}
    for mode in ('diagnostic','restore'):
        asset=host.package.assets(mode);files[asset['name']]=asset['payload']
        files[asset['name'][:-4]+'.sig']=bytes(256) # Fake peer only; not signature proof.
    return dict(**item,files=files)

legacy.item=target

class RetryProbeInstallerChecks(legacy.InstallerTests):
    loop_factory=asyncio.SelectorEventLoop

class BindingChecks(unittest.TestCase):
    def test_only_new_fixed_pair_and_preserved_installer_are_bound(self):
        self.assertIs(host.install.package,host.release)
        self.assertEqual(host.install.PRIVATE,host.package.PRIVATE)
        self.assertEqual(host.update.PRIVATE,host.package.PRIVATE)
        self.assertEqual(host.host.__file__,host.__file__)
        self.assertEqual(host.package.TARGET_SHA,host.release.release.TARGET_SHA)

if __name__=='__main__':unittest.main(verbosity=2)
