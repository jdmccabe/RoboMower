"""A normal spot edit is bound to one reviewed scalar and one setter call."""
import struct
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock,patch

from ble_status import frame
import change_spot_sensitivity as change


class SpotChangeTests(unittest.TestCase):
    def test_normal_contract_retains_the_audited_public_signatures(self):
        import spot_sensitivity_probe as probe
        baseline=probe.definitions();current=change.definitions()
        rows={row['key']:row for row in baseline['methods']}
        self.assertEqual(current['metadata_sha256'],baseline['metadata_sha256'])
        self.assertEqual(current['method'],rows['setter'])
        self.assertEqual(current['context_method'],rows['state'])

    def session(self,value=3,enabled=False):
        session=change.ChangeSession(None,{'expected_value':2,'expected_enabled':enabled,'value':value})
        session.identity_verified=True;session.observed_at=time.monotonic()
        return session

    def test_enum_zero_and_four_are_exact_values_and_a_write_cannot_repeat(self):
        for value in (0,4):
            session=self.session(value);session.arm({'available':True,'enabled':False,'sensitivity':2})
            packet=frame(session.channel,b'\0\xaf'+struct.pack('<HHH',4710,4,1)+bytes((value,)))
            prepared=session.prepare_request(packet)
            self.assertEqual(prepared[18:-2],bytes((value,)))
            self.assertTrue(session.sent)
            with self.assertRaises(RuntimeError):session.prepare_request(packet)

    def test_expected_flag_value_identity_and_age_must_match(self):
        for change_key in ('identity','age','value','enabled','available'):
            session=self.session();spot={'available':True,'enabled':False,'sensitivity':2}
            if change_key=='identity':session.identity_verified=False
            elif change_key=='age':session.observed_at-=6
            elif change_key=='value':spot['sensitivity']=1
            elif change_key=='enabled':spot['enabled']=True
            else:spot['available']=False
            with self.assertRaises(RuntimeError,msg=change_key):session.arm(spot)
        session=self.session(enabled=True)
        session.arm({'available':True,'enabled':True,'sensitivity':2})
        self.assertTrue(session.armed)

    def test_payload_rejects_boolean_enum_strings_unknown_codes_and_extra_fields(self):
        valid={'expected_value':2,'expected_enabled':False,'value':0}
        self.assertEqual(change.validate_params(valid),valid)
        for replacement in ({'value':False},{'value':'0'},{'value':5},{'expected_value':-1},
                            {'expected_enabled':0},{'pin':'1234'}):
            with self.assertRaises(RuntimeError):change.validate_params({**valid,**replacement})

    def test_wrong_setter_payload_login_and_motion_are_rejected(self):
        session=self.session();session.arm({'available':True,'enabled':False,'sensitivity':2})
        for operation,arguments in (((4710,2),b'\1'),((4664,4),b'\0\0'),((4586,4),b''),((5296,8),b''),((4710,4),b'\2')):
            packet=frame(session.channel,b'\0\xaf'+struct.pack('<HHH',*operation,len(arguments))+arguments)
            with self.assertRaises(RuntimeError):session.prepare_request(packet)


class WorkflowTests(unittest.IsolatedAsyncioTestCase):
    async def run_case(self,*,initial=2,lost_ack=False,readback_failure=False,expected=2):
        class Client:
            def __init__(self,*args,**kwargs):pass
            async def __aenter__(self):return self
            async def __aexit__(self,*args):pass
            start_notify=AsyncMock();stop_notify=AsyncMock()
        class Session(change.ChangeSession):
            instances=[]
            def __init__(self,client,params):
                super().__init__(client,params);self.value=initial;self.writes=0;self.reads=0;self.instances.append(self)
            async def read_status(self,*args,**kwargs):
                self.report['queries']=[{'result':0,'text':change.VERSION},
                    {'result':0,'payload_hex':'01000000','value':1}]
            async def getter(self,spec):
                self.reads+=1
                if readback_failure and self.writes:raise TimeoutError('Readback unavailable')
                values={'available':True,'enabled':False,'sensitivity':self.value,'mowerState':2}
                return {'result':0,'values':{name:{'value':values.get(name,True)} for name,*_ in spec['outputs']}}
            async def write_value(self):
                packet=frame(self.channel,b'\0\xaf'+struct.pack('<HHH',4710,4,1)+bytes((self.params['value'],)))
                self.prepare_request(packet);self.writes+=1;self.value=self.params['value']
                if lost_ack:raise TimeoutError('Acknowledgement unavailable')
                return 0
            close_link=AsyncMock()
        record={'request_id':'fixture','write_attempted':False}
        params={'expected_value':expected,'expected_enabled':False,'value':3}
        with TemporaryDirectory() as directory,patch.object(change,'BleakClient',Client),\
                patch.object(change,'ChangeSession',Session),patch.object(change.asyncio,'sleep',AsyncMock()):
            try:await change.capture(record,Path(directory)/'result.json','00:00:00:00:00:01',1,params,True)
            except RuntimeError as error:record['error']=str(error)
        return record,Session.instances[0]

    async def test_already_set_and_changed_preflight_do_not_write(self):
        record,session=await self.run_case(initial=3)
        self.assertTrue(record['already_set']);self.assertEqual(session.writes,0)
        record,session=await self.run_case(initial=1)
        self.assertIn('configuration changed',record['error']);self.assertFalse(record['write_attempted'])
        self.assertEqual(session.writes,0)

    async def test_lost_acknowledgement_reads_back_without_resubmitting(self):
        record,session=await self.run_case(lost_ack=True)
        self.assertEqual(session.writes,1);self.assertTrue(record['write_attempted'])
        self.assertIn('Acknowledgement unavailable',record['write_error'])
        self.assertEqual(record['after_snapshot']['queries'][-1]['values']['sensitivity']['value'],3)
        self.assertEqual(session.reads,12)

    async def test_failed_readback_preserves_the_single_submission(self):
        record,session=await self.run_case(readback_failure=True)
        self.assertEqual(session.writes,1);self.assertEqual(record['setter_result'],0)
        self.assertNotIn('after_snapshot',record);self.assertIn('Readback unavailable',record['readback_error'])
