"""Known storage hashes use their file deadline without widening wire access."""
import asyncio
from contextlib import asynccontextmanager
import struct
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import logging_network_status_host as host
from ble_status import frame
import native_delivery_ble_complete as paced

HASH=(5826,1)
SERVICES=SimpleNamespace(get_characteristic=lambda _:SimpleNamespace(properties=['write']))


class DeadlineTests(unittest.IsolatedAsyncioTestCase):
    loop_factory=asyncio.SelectorEventLoop

    async def test_delayed_storage_reply_is_admitted_but_status_keeps_its_short_budget(self):
        active=[]
        @asynccontextmanager
        async def deadline(seconds):
            active.append(seconds)
            try:yield
            finally:active.pop()
        class Radio:
            services=SERVICES
            def __init__(self):self.buffer=bytearray();self.operations=[]
            async def write_gatt_char(self,uuid,raw,response=False):
                self.buffer.extend(raw)
                if len(self.buffer)<4 or len(self.buffer)<int.from_bytes(self.buffer[2:4],'little')+4:return
                request=bytes(self.buffer);self.buffer.clear();op=struct.unpack_from('<HH',request,12)
                self.operations.append(op)
                # Model a reply that needs30 seconds without sleeping or
                # changing production framing. The old12-second budget fails.
                required=30 if op==HASH else 1
                if active[-1]<required:raise TimeoutError('Modeled storage response exceeds the active deadline')
                body=(struct.pack('<I',32)+b'x'*32) if op==HASH else b'\5'
                reply=frame(int.from_bytes(request[4:8],'little'),b'\1'+request[11:12]+
                            struct.pack('<HHBH',*op,0,len(body))+body)
                self.session.receive(None,reply)
        item=host.package.assets('diagnostic');files={}
        for mode in ('diagnostic','restore'):
            asset=host.package.assets(mode);files[asset['name']]=asset['payload']
            name=asset['name'][:-4]+'.sig';files[name]=(host.package.PAIR/mode/name).read_bytes()
        for factory in (host.StatusSession,lambda client:host.PacedInstallSession(client,dict(**item,files=files))):
            radio=Radio();session=factory(radio);radio.session=session;session.channel=7;session.identity_verified=True
            argument=b'\1\1\0cxu-fw-sha256-000000\0'
            with patch.object(paced.asyncio,'timeout',deadline):
                self.assertEqual(await session.rpc(HASH,argument),struct.pack('<I',32)+b'x'*32)
                self.assertEqual(await session.rpc((4586,2)),b'\5')
                session.inspection.clear()
                with self.assertRaises(TimeoutError):await session.rpc(HASH,argument)
            self.assertFalse(active)

    async def test_storage_classification_cannot_add_arbitrary_hashes_or_any_write(self):
        session=host.StatusSession(SimpleNamespace(services=SERVICES));session.channel=7;session.identity_verified=True
        self.assertEqual(len(session.inspection),128)
        packet=lambda op,raw:frame(7,b'\0\xaf'+struct.pack('<HHH',*op,len(raw))+raw)
        for op,raw in [(HASH,b'\1\1\0arbitrary\0'),(HASH,b'\1\1\0cxu-fw-sha256-200000\0'),
                       ((4826,5),b'x'),((5916,3),b'\0'),(host.owner.CYCLE,b'\3')]:
            with self.subTest(op=op),self.assertRaises(RuntimeError):session.prepare_request(packet(op,raw))


if __name__=='__main__':unittest.main()
