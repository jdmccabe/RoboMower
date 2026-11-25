"""Offline restart framing, replay prevention and inert observer acceptance."""
import struct
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
import inert_handoff_host as host
from ble_tls_trust_test import TrustSession
from ble_status import valid_frame
from test_native_staged_loader import NativeBoot,STACK,RETURN,inert_payload,staged
from unicorn.arm_const import UC_ARM_REG_SP,UC_ARM_REG_LR,UC_ARM_REG_R8

class FakeClient:
    def __init__(self,fail=False):self.parts=[];self.fail=fail
    async def write_gatt_char(self,uuid,data,response):
        self.parts.append(data)
        if self.fail:raise TimeoutError('Injected interrupted send')

class FakeSession(TrustSession):
    async def service(self,major,minor,data=b''):
        assert (major,minor,data)==(4664,0,b'');return b'\2'

class RestartTests(unittest.IsolatedAsyncioTestCase):
    async def test_sends_only_one_normal_restart_frame(self):
        client=FakeClient();s=FakeSession(client);r={};snapshots=[]
        await host.send_restart_once(s,r,lambda:snapshots.append(dict(r)))
        raw=b''.join(client.parts);self.assertTrue(valid_frame(raw))
        self.assertEqual(raw[12:18],struct.pack('<HHH',4562,0,0))
        self.assertTrue(snapshots[0]['restart_transmission_begun'])
        with self.assertRaises(RuntimeError):await host.send_restart_once(s,r,lambda:None)
        self.assertEqual(b''.join(client.parts),raw)
    async def test_interrupted_send_cannot_be_replayed(self):
        client=FakeClient(True);s=FakeSession(client);r={}
        with self.assertRaises(TimeoutError):await host.send_restart_once(s,r,lambda:None)
        self.assertTrue(r['restart_transmission_begun'])
        with self.assertRaises(RuntimeError):await host.send_restart_once(s,r,lambda:None)
        self.assertEqual(len(client.parts),1)

class ObserverTests(unittest.TestCase):
    def test_native_final_branch_has_expected_entry_and_stack_before_execution(self):
        class Guard(NativeBoot):
            held=False
            def hook(self,cpu,address,size,user):
                if address==0x0801CFA8:self.held=True;cpu.emu_stop()
                else:super().hook(cpu,address,size,user)
        payload=inert_payload(4097);vm=Guard(staged(payload))
        vm.cpu.reg_write(UC_ARM_REG_SP,STACK);vm.cpu.reg_write(UC_ARM_REG_LR,RETURN|1)
        vm.cpu.emu_start(0x0801CF5D,RETURN+2,count=5000000)
        self.assertTrue(vm.held);self.assertEqual(vm.cpu.reg_read(UC_ARM_REG_SP),0x2004F000)
        self.assertEqual(vm.cpu.reg_read(UC_ARM_REG_R8),0x20000009)
        self.assertEqual(vm.cpu.mem_read(0x20000000,len(payload)),payload);self.assertIsNone(vm.entered)
    def test_entered_fixture_changes_only_flag_and_marker(self):
        payload=bytes(512);expected=bytearray(payload)
        struct.pack_into('<H',expected,0,0xB6B6);struct.pack_into('<I',expected,0x100,0x434F4458)
        self.assertEqual(host.entered_image(payload),expected)
    def test_default_and_missing_readiness_never_access_usb(self):
        with patch.object(host,'validate_preparation',return_value=(b'inert',{})),patch.object(host.rb.proven,'probe_inventory',side_effect=AssertionError('USB access')):
            self.assertEqual(host.main([]),0)
            with self.assertRaises(RuntimeError):host.main(['--execute'])

if __name__=='__main__':unittest.main(verbosity=2)
