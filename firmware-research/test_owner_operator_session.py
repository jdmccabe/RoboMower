"""Owner login uses one current transaction and never stores its PIN frame."""
import asyncio
import json
import struct
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock,patch

from ble_status import frame
import owner_operator_session as owner


class OperatorTests(unittest.TestCase):
    def session(self):
        session=owner.OwnerOperatorSession(None)
        session.channel=1;session.identity_verified=True;session.counter_observed_at=time.monotonic()
        return session

    def test_four_digit_pin_is_not_a_command_argument_or_a_guessed_number(self):
        self.assertEqual(owner.parse_pin('0000'),'0000')
        for text in ('123','12345','12ab',' 1234','1234\nother','１２３４'):
            with self.assertRaises(ValueError):owner.parse_pin(text)

    def test_login_is_one_shot_and_uses_the_current_transaction_id(self):
        session=self.session();session.transaction_id=11
        session.arm('1234',2,0)
        prepared=session.prepare_request(frame(session.channel,b'\0\xaf'+struct.pack('<HHH',4664,4,2)+struct.pack('<H',1234)))
        self.assertEqual(prepared[11],12)
        self.assertTrue(session.login_attempted)
        with self.assertRaises(RuntimeError):session.prepare_request(prepared)
        with self.assertRaises(RuntimeError):session.arm('1234',2,0)

    def test_identity_counter_age_level_and_payload_guard_login(self):
        for kind in ('identity','counter','age','level'):
            session=self.session()
            if kind=='identity':session.identity_verified=False
            if kind=='age':session.counter_observed_at-=6
            with self.assertRaises(RuntimeError,msg=kind):session.arm('1234',0 if kind=='counter' else 2,1 if kind=='level' else 0)
        session=self.session();session.arm('1234',2,0)
        with self.assertRaises(RuntimeError):session.prepare_request(frame(session.channel,b'\0\xaf'+struct.pack('<HHH',4664,4,2)+b'\0\0'))

    def test_settings_service_advanced_update_and_motion_requests_are_refused(self):
        session=self.session()
        for major,minor,data in ((4664,10,b'\2'),(4664,8,b''),(4664,11,b'key'),(4710,4,b'\2'),(5296,8,b''),(4586,4,b'')):
            with self.assertRaises(RuntimeError):session.prepare_request(frame(session.channel,b'\0\xaf'+struct.pack('<HHH',major,minor,len(data))+data))

    @unittest.skipUnless(owner.MODEL.is_file(),'Original private metadata is unavailable.')
    def test_exact_schema_is_checked_against_original_metadata(self):
        owner.audit_metadata()


class SecretExchangeTests(unittest.IsolatedAsyncioTestCase):
    async def test_secret_uses_correlated_reply_and_is_redacted(self):
        session=owner.OwnerOperatorSession(None);session.channel=1
        session.identity_verified=True;session.counter_observed_at=time.monotonic();session.transaction_id=7
        class Client:
            buffer=bytearray()
            async def write_gatt_char(self,uuid,data,response):
                self.buffer.extend(data)
                if len(self.buffer)<4 or len(self.buffer)<int.from_bytes(self.buffer[2:4],'little')+4:return
                request=bytes(self.buffer);self.buffer.clear()
                self.request=request
                # A previous transaction's successful reply cannot complete this login.
                for transaction,code in ((7,9),(request[11],0)):
                    packet=frame(session.channel,b'\1'+bytes((transaction,))+struct.pack('<HHBH',4664,4,code,0))
                    session.receive(None,packet)
        session.client=Client();session.arm('1234',2,0)
        reply=await session.enter_pin()
        self.assertEqual(reply,0);self.assertEqual(session.client.request[11],8)
        self.assertEqual(session.report['sent_packets'],[{'operation':[4664,4],'transaction_id':8,'payload':'REDACTED'}])
        self.assertEqual(session.report['received_chunks'],[])
        self.assertNotIn(session.client.request.hex(),json.dumps(session.report))
        self.assertIsNone(session.pin_payload)
        with self.assertRaises(RuntimeError):await session.enter_pin()

    async def test_normal_exchange_cannot_log_a_pin_frame(self):
        session=owner.OwnerOperatorSession(None)
        packet=frame(session.channel,b'\0\xaf'+struct.pack('<HHH',4664,4,2)+b'\0\0')
        with self.assertRaises(RuntimeError):await session.exchange(packet,lambda p:True)
        self.assertEqual(session.report['sent_packets'],[])


class CheckWorkflowTests(unittest.IsolatedAsyncioTestCase):
    async def run_case(self,*,pin='1234',remaining=2,rejected=False,authenticated=1):
        import check_owner_operator as check
        class Client:
            def __init__(self,*args,**kwargs):pass
            async def __aenter__(self):return self
            async def __aexit__(self,*args):pass
            start_notify=AsyncMock();stop_notify=AsyncMock()
        class Session(owner.OwnerOperatorSession):
            instances=[]
            def __init__(self,client):
                super().__init__(client);self.level=0;self.calls=[];self.instances.append(self)
            async def read_status(self,*args,**kwargs):
                self.report['queries']=[{'result':0,'text':owner.VERSION},{'result':0,'payload_hex':'01000000','value':1}]
            async def getter(self,spec):
                self.calls.append(tuple(spec['operation']))
                if spec['key']=='logout':
                    self.prepare_request(frame(self.channel,b'\0\xaf'+struct.pack('<HHH',4664,15,0)));self.level=0
                values={'loginLevel':self.level,'operatorPin':remaining,'operator':2,'service':2,'advanced':2}
                return {'result':0,'values':{name:{'value':values[name]} for name,*_ in spec['outputs']}}
            async def enter_pin(self):
                self.prepare_request(frame(self.channel,b'\0\xaf'+struct.pack('<HHH',4664,4,2)+self.pin_payload))
                self.pin_payload=None;self.level=0 if rejected else authenticated
                return 1 if rejected else 0
            close_link=AsyncMock()
        record={}
        with TemporaryDirectory() as directory,patch.object(check,'BleakClient',Client),patch.object(check,'OwnerOperatorSession',Session),\
                patch.object(check.asyncio,'sleep',AsyncMock()):
            try:await check.capture(record,Path(directory)/'result.json','00:00:00:00:00:01',1,pin)
            except RuntimeError:record['failed']=True
        return record,Session.instances[0]

    async def test_public_preflight_never_submits_pin_or_logout(self):
        record,session=await self.run_case(pin=None)
        self.assertEqual(record['status'],'PUBLIC_OWNER_OPERATOR_PREFLIGHT_VERIFIED')
        self.assertTrue(record['ready_for_one_owner_pin'])
        self.assertFalse(session.login_attempted);self.assertFalse(session.logout_sent)
        self.assertEqual(session.calls,[(4664,0),(4664,22)])

    async def test_success_checks_operator_and_logs_out_once(self):
        record,session=await self.run_case()
        self.assertEqual(record['status'],'OWNER_OPERATOR_LOGIN_LOGOUT_VERIFIED')
        self.assertTrue(session.login_attempted);self.assertTrue(session.logout_sent)
        self.assertEqual(record['level_authenticated']['values']['loginLevel']['value'],1)
        self.assertEqual(record['level_after_logout']['values']['loginLevel']['value'],0)
        self.assertEqual(session.calls.count((4664,15)),1)

    async def test_zero_counter_does_not_attempt_login(self):
        record,session=await self.run_case(remaining=0)
        self.assertTrue(record['failed']);self.assertFalse(session.login_attempted);self.assertFalse(session.logout_sent)

    async def test_rejection_or_unexpected_role_still_logs_out_without_retry(self):
        for options in ({'rejected':True},{'authenticated':3}):
            record,session=await self.run_case(**options)
            self.assertTrue(record['failed']);self.assertTrue(session.login_attempted);self.assertTrue(session.logout_sent)
            self.assertEqual(record['level_after_logout']['values']['loginLevel']['value'],0)
            self.assertEqual(session.calls.count((4664,15)),1)
