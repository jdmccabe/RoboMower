"""Status parsing, one-read guard and inherited owner transaction; no mower."""
import asyncio
import struct
from types import SimpleNamespace
import unittest

import logging_network_status_host as host
from ble_status import frame

SERVICES=SimpleNamespace(get_characteristic=lambda _:SimpleNamespace(properties=['write']))
legacy=host.package.isolated('test_native_delivery_install')
legacy.install=SimpleNamespace(**vars(host.install))


class TestInstallSession(host.PacedInstallSession):
    def __init__(self,client,item,**options):
        super().__init__(client if client is not None else SimpleNamespace(services=SERVICES),item,**options)


# Fake transport only: ordinary ATT write responses avoid sleeping between
# simulated fragments. The production class still uses discovered properties.
legacy.Radio.services=SERVICES
legacy.install.InstallSession=TestInstallSession


def target():
    item=host.package.assets('diagnostic');files={}
    for mode in ('diagnostic','restore'):
        asset=host.package.assets(mode);files[asset['name']]=asset['payload']
        files[asset['name'][:-4]+'.sig']=bytes(256)  # Modeled transfer bytes, not RSA proof.
    return dict(**item,files=files)


legacy.item=target


class StatusOwnerInstallerTests(legacy.InstallerTests):
    # These peers use only in-memory queues. They do not need Windows IOCP,
    # whose initialization can stall in the desktop tool's child processes.
    loop_factory=asyncio.SelectorEventLoop


class StatusHostTests(unittest.TestCase):
    def test_fixed_status_schema_and_blocker_labels_preserve_raw_values(self):
        values=[64,0x314e4d52,1,1,0,0,1,1,0,1,1,0,0,1,0,512,1]
        result=host.decode(struct.pack('<17I',*values))
        self.assertEqual(result['blocked_by'],['tls_on_or_unknown'])
        self.assertEqual(result['tls_enabled'],1);self.assertFalse(result['atomic_snapshot'])
        for raw in (bytes(68),struct.pack('<17I',*values)[:-1]):
            with self.assertRaises(RuntimeError):host.decode(raw)

    def test_one_fixed_read_requires_identity_full_image_and_forbids_control(self):
        session=host.StatusSession(SimpleNamespace(services=SERVICES));session.channel=1
        packet=lambda op,data:frame(1,b'\0\xaf'+struct.pack('<HHH',*op,len(data))+data)
        query=packet(host.GET,host.ARGUMENT)
        with self.assertRaises(RuntimeError):session.prepare_request(query)
        session.identity_verified=session.image_verified=True
        session.prepare_request(query)
        with self.assertRaises(RuntimeError):session.prepare_request(query)
        for op,data in [((4664,4),b'\0\0'),((4842,1),bytes(196)),((4826,5),b'x'),
                        (host.owner.CYCLE,b'\3'),((5916,3),b'\0'),((4562,0),b'')]:
            with self.subTest(op=op),self.assertRaises(RuntimeError):session.prepare_request(packet(op,data))


if __name__=='__main__':unittest.main()
