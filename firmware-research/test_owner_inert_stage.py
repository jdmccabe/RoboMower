"""Offline one-shot staging guards, file readback and ambiguous-result checks."""
import asyncio
import struct
import unittest
from unittest.mock import patch
import owner_inert_stage as stage
import owner_inert_upload as package


class FakeSession:
    def __init__(self, fault=None):
        self.files=package.bundle();self.fault=fault;self.calls=[];self.handles={};self.next_handle=0
    async def rpc(self,major,minor,data=b''):
        self.calls.append((major,minor,data))
        values={(96,0):b'40.16_Main-App-P21NA_112.3\0',(5296,6):b'\1',(5296,7):b'\0',
                (5296,31):b'\0',(5296,38):b'\0',(4826,0):b'\1',(4826,1):b'\1\0\0\0\0',(4106,20):b'\x28'}
        if (major,minor) in values:
            if self.fault=='low_battery' and (major,minor)==(4106,20):return 0,b'\x13'
            if self.fault=='auto_apply' and (major,minor)==(5296,31):return 0,b'\1'
            return 0,values[major,minor]
        assert major in (4826,4842)
        if (major,minor)==(4842,1):
            assert data==stage.STAGE_ARGUMENT and self.handles=={}
            if self.fault=='lost_stage_reply':raise TimeoutError('Injected ambiguous staging')
            if self.fault=='stage_reject':return 1,b''
            return 0,b''
        if minor==2:
            name=data[5:-1].decode();assert data[:5]==b'\0\1\0\0\0'
            self.next_handle+=1;handle=struct.pack('<I',self.next_handle);self.handles[handle]=[name,0]
            return 0,handle
        if minor==4:
            handle,count=data[:4],int.from_bytes(data[4:],'little');name,offset=self.handles[handle]
            content=self.files[name][offset:offset+count];self.handles[handle][1]+=len(content)
            if self.fault=='changed_file' and offset==0 and name==package.PAYLOAD_NAME:
                content=bytes([content[0]^1])+content[1:]
            return 0,struct.pack('<I',len(content))+content
        if minor==3:
            del self.handles[data]
            if self.fault=='lost_close_reply':raise TimeoutError('Injected ambiguous close')
            return 0,b''
        raise AssertionError('Unexpected command')


class StagingTests(unittest.IsolatedAsyncioTestCase):
    async def test_exact_readback_precedes_single_stage_no_reset(self):
        s=FakeSession();r={};saved=[]
        await stage.stage(s,s.files,r,lambda:saved.append(dict(r)))
        self.assertEqual(r['status'],'NATIVE_SIGNED_INERT_STAGING_ACKNOWLEDGED_READBACK_PENDING')
        self.assertEqual(len(r['file_readbacks']),2)
        self.assertTrue(saved[0]['stage_command_may_have_been_sent'])
        self.assertEqual(sum((a,b)==(4842,1) for a,b,_ in s.calls),1)
        self.assertFalse(r['reset_requested']);self.assertFalse(r['installer_execution_requested'])
    async def test_state_capacity_or_file_failure_never_stages(self):
        for fault in ('low_battery','auto_apply','changed_file','lost_close_reply'):
            with self.subTest(fault=fault):
                s=FakeSession(fault);r={}
                with self.assertRaises((RuntimeError,TimeoutError)):await stage.stage(s,s.files,r,lambda:None)
                self.assertFalse(any(a==4842 for a,_,_ in s.calls));self.assertEqual(s.handles,{})
                self.assertLessEqual(sum((a,b)==(4826,3) for a,b,_ in s.calls),1)
    async def test_ambiguous_or_rejected_stage_is_not_retried(self):
        for fault in ('lost_stage_reply','stage_reject'):
            s=FakeSession(fault);r={}
            with self.assertRaises((RuntimeError,TimeoutError)):await stage.stage(s,s.files,r,lambda:None)
            self.assertTrue(r['stage_command_may_have_been_sent'])
            self.assertEqual(sum((a,b)==(4842,1) for a,b,_ in s.calls),1)
    async def test_transport_blocks_reset_motors_and_other_packages(self):
        s=stage.StageSession(None)
        for major,minor,data in ((4562,0,b''),(4842,2,b''),(4826,7,b'anything'),(4842,1,b'wrong'),(4826,2,b'wrong')):
            with self.assertRaises((ValueError,RuntimeError)):await s.rpc(major,minor,data)
        s.stage_sent=True
        with self.assertRaises(RuntimeError):await s.rpc(4842,1,stage.STAGE_ARGUMENT)


class OfflineDefaultTests(unittest.TestCase):
    def test_default_and_missing_readiness_do_not_access_mower_or_claim(self):
        with patch.object(stage,'validate_preparation',return_value=({},{})),patch.object(stage,'execute',side_effect=AssertionError('Live access')):
            self.assertEqual(stage.main([]),0)
            with self.assertRaises(RuntimeError):stage.main(['--execute'])


if __name__=='__main__':unittest.main(verbosity=2)
