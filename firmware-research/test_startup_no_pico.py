"""Offline admission, absent-probe gate and read-only observation framing."""
import struct
import json
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch,AsyncMock
from ble_status import frame,valid_frame
import startup_no_pico as host

def queries():
    return [{'result':0,'text':host.VERSION},{'result':0,'value':123456789},
            *[{'result':0,'value':x} for x in (92,1,0,0,0)]]

class Gates(unittest.TestCase):
    def test_wrong_identity_battery_or_active_update_is_refused(self):
        host.admit(queries())
        for index,value in ((1,1),(2,19),(3,2),(4,1),(5,1),(6,1)):
            data=queries();data[index]['value']=value
            with self.subTest(index=index),self.assertRaises(RuntimeError):host.admit(data)
        data=queries();data[0]['text']='other'
        with self.assertRaises(RuntimeError):host.admit(data)
    def test_default_and_missing_readiness_never_check_hardware(self):
        with patch.object(host,'preparation',return_value={}),patch.object(host,'pico_absent',side_effect=AssertionError('USB access')):
            self.assertEqual(host.main([]),0)
            with self.assertRaises(RuntimeError):host.main(['--execute'])
            with self.assertRaises(RuntimeError):host.main(['--execute','--owner-ready'])
    def test_present_pico_is_refused(self):
        class Result:stdout='{"InstanceId":"USB..."}'
        with patch.object(host.subprocess,'run',return_value=Result()):
            with self.assertRaises(RuntimeError):host.pico_absent()
    def test_log_sequence_ignores_other_files(self):
        self.assertEqual(host.last_log([{'path':'other_99999'},{'path':'LogMultiFile/debug_95462.log.gzip'},
                                       {'path':'LogMultiFile/debug_95463.log'}]),95463)
    def test_passive_powered_probe_is_not_reported_as_physically_detached(self):
        with tempfile.TemporaryDirectory() as tmp:
            private=Path(tmp)
            with patch.object(host,'PRIVATE',private),patch.object(host,'CLAIM',private/'claim'),patch.object(host,'preparation',return_value={}),patch.object(host,'pico_absent') as inventory,patch.object(host,'execute',new=AsyncMock(return_value=0)):
                self.assertEqual(host.main(['--execute','--owner-ready','--probe-mode','passive-powered']),0)
                inventory.assert_called_once()
            record=json.loads(next(private.glob('*/result.json')).read_text())
            self.assertEqual(record['probe_mode'],'passive-powered')
            self.assertFalse(record['pico_disconnected'])

class Wire(unittest.IsolatedAsyncioTestCase):
    async def test_link_uses_advertised_main_identity_before_keep_awake(self):
        class Client:
            async def start_notify(self,*args):pass
        class Session:
            report={'queries':queries()}
            def receive(self,*args):pass
            async def read_status(self,*args,**kwargs):self.target=(args,kwargs)
        s=Session()
        with patch.object(host,'StartupSession',return_value=s),patch.object(host.asyncio,'sleep',new=AsyncMock()),patch.object(host,'keep_awake',new=AsyncMock()) as awake:
            await host.linked(Client())
            self.assertEqual(s.target[0],('Main',40))
            awake.assert_awaited_once_with(s)
    async def test_observation_request_is_version_only(self):
        class Session:
            channel=0x1234
            async def exchange(self,packet,predicate):
                assert valid_frame(packet)
                assert packet[12:18]==struct.pack('<HHH',96,0,0)
                data=host.VERSION.encode()+b'\0'
                response=frame(self.channel,b'\1\xaf'+struct.pack('<HHBH',96,0,0,len(data))+data)
                assert predicate(response);return response
        await host.version_only(Session())
    async def test_bad_gate_never_authenticates_or_restarts(self):
        class Session:
            report={'queries':queries()}
            async def authenticate_service(self,key):raise AssertionError('Unexpected authentication')
        Session.report['queries'][2]['value']=19
        with tempfile.TemporaryDirectory() as tmp,patch.object(host,'send_restart_once',side_effect=AssertionError('Restart')):
            with self.assertRaises(RuntimeError):await host.restart_once(Session(),Path(tmp),{},lambda:None)
    async def test_ambiguous_restart_claim_is_not_replayed(self):
        class Session:
            report={'queries':queries()}
            async def authenticate_service(self,key):pass
        async def interrupted(session,record,persist):record['restart_transmission_begun']=True;raise TimeoutError('lost send')
        with tempfile.TemporaryDirectory() as tmp:
            run=Path(tmp);record={}
            with patch.object(host,'CLAIM',run/'claim.json'),patch.object(host,'service_key',return_value=None),patch.object(host,'send_restart_once',side_effect=interrupted):
                with self.assertRaises(TimeoutError):await host.restart_once(Session(),run,record,lambda:None)
                self.assertTrue((run/'claim.json').exists())
                with self.assertRaises(RuntimeError):await host.restart_once(Session(),run,record,lambda:None)

if __name__=='__main__':unittest.main(verbosity=2)
