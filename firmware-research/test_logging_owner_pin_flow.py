"""Actual private PIN framing, flow control, correlation and one-use cleanup."""
import asyncio
import json
import struct
import time
from types import SimpleNamespace
import unittest

from ble_status import frame,valid_frame
import logging_network_status_host as host
import owner_operator_session as unpaced


class Peer:
    def __init__(self,*,response=False,code=0,fail=False):
        props=['write'] if response else ['write-without-response']
        self.services=SimpleNamespace(get_characteristic=lambda _:SimpleNamespace(properties=props))
        self.response,self.code,self.fail=response,code,fail
        self.buffer=bytearray();self.previous=None;self.fragments=[];self.completed=0

    async def write_gatt_char(self,uuid,data,response=False):
        now=time.monotonic()
        if not response and self.previous is not None and now-self.previous<0.004:
            raise TimeoutError('Modeled peripheral dropped an unpaced fragment')
        self.previous=now;self.fragments.append((len(data),response));self.buffer.extend(data)
        if len(self.buffer)<4 or len(self.buffer)<int.from_bytes(self.buffer[2:4],'little')+4:return
        request=bytes(self.buffer);self.buffer.clear();self.completed+=1
        assert valid_frame(request) and tuple(struct.unpack_from('<HH',request,12))==(4664,4)
        assert request[18:-2]==struct.pack('<H',1234)
        if self.fail:raise TimeoutError('Modeled uncertain login outcome')
        # A stale successful reply may not finish the current login.
        for transaction,code in ((request[11]-1,0),(request[11],self.code)):
            self.session.receive(None,frame(self.session.channel,b'\1'+bytes([transaction])+
                                            struct.pack('<HHBH',4664,4,code,0)))


def target():
    item=host.package.assets('diagnostic');files={}
    for mode in ('diagnostic','restore'):
        asset=host.package.assets(mode);files[asset['name']]=asset['payload']
        files[asset['name'][:-4]+'.sig']=bytes(256)  # Transfer fixture, not signature evidence.
    return dict(**item,files=files)


class PinFlowTests(unittest.IsolatedAsyncioTestCase):
    loop_factory=asyncio.SelectorEventLoop

    def arm(self,session,peer):
        peer.session=session;session.channel=7;session.identity_verified=True;session.image_verified=True
        session.transaction_id=7;session.counter_observed_at=time.monotonic();session.arm('1234',5,0)

    async def test_original_private_loop_reproduces_unpaced_fragment_failure(self):
        peer=Peer();session=unpaced.OwnerOperatorSession(peer);self.arm(session,peer)
        with self.assertRaises(TimeoutError):await session.enter_pin()
        self.assertEqual(peer.completed,0);self.assertTrue(session.login_attempted);self.assertIsNone(session.pin_payload)

    async def test_discovered_flow_control_returns_exact_result_and_keeps_pin_private(self):
        for response in (False,True):
            peer=Peer(response=response);session=host.PacedInstallSession(peer,target());self.arm(session,peer)
            self.assertEqual(await session.enter_pin(),0)
            self.assertEqual(peer.completed,1);self.assertTrue(all(flag==response for _,flag in peer.fragments))
            self.assertTrue(session.login_attempted);self.assertFalse(session.armed);self.assertIsNone(session.pin_payload)
            self.assertFalse(any(op==(4664,4) for op,_ in session.inspection))
            records=session.report['sent_packets'];self.assertEqual(len(records),1)
            self.assertEqual(records[0]['payload'],'REDACTED');self.assertTrue(records[0]['acknowledged'])
            self.assertNotIn('1234',json.dumps(session.report));self.assertEqual(session.report['received_chunks'],[])
            with self.assertRaises(RuntimeError):await session.enter_pin()
            self.assertEqual(peer.completed,1)

    async def test_rejection_is_returned_without_elevating_role_or_sending_another_pin(self):
        peer=Peer(code=1);session=host.PacedInstallSession(peer,target());self.arm(session,peer)
        self.assertEqual(await session.enter_pin(),1)
        self.assertFalse(session.operator_verified);self.assertEqual(peer.completed,1)
        with self.assertRaises(RuntimeError):await session.enter_pin()

    async def test_uncertain_reply_clears_pin_and_forbids_replay(self):
        peer=Peer(fail=True);session=host.PacedInstallSession(peer,target());self.arm(session,peer)
        with self.assertRaises(TimeoutError):await session.enter_pin()
        self.assertTrue(session.login_attempted);self.assertIsNone(session.pin_payload);self.assertFalse(session.armed)
        self.assertEqual(session.report['sent_packets'][0]['payload'],'REDACTED')
        self.assertFalse(any(op==(4664,4) for op,_ in session.inspection))
        with self.assertRaises(RuntimeError):await session.enter_pin()
        self.assertEqual(peer.completed,1)


if __name__=='__main__':unittest.main()
