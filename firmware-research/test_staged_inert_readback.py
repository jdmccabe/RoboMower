"""Native pre-handoff guard and offline host acceptance; no hardware access."""
from pathlib import Path
import tempfile
import struct
import unittest
from unittest.mock import patch
from test_native_staged_loader import NativeBoot,STACK,RETURN,staged,inert_payload
from unicorn.arm_const import UC_ARM_REG_SP,UC_ARM_REG_LR,UC_ARM_REG_R0
import staged_inert_readback_host as host

class ReadbackTests(unittest.TestCase):
    def test_native_guard_is_after_body_check_before_any_execution_sram_copy(self):
        class Guard(NativeBoot):
            held=False
            def hook(self,cpu,address,size,user):
                if address==0x0801CF76:self.held=True;cpu.emu_stop()
                else:super().hook(cpu,address,size,user)
        payload=inert_payload(4097);vm=Guard(staged(payload));before=bytes(vm.cpu.mem_read(0x20000000,len(payload)))
        vm.cpu.reg_write(UC_ARM_REG_SP,STACK);vm.cpu.reg_write(UC_ARM_REG_LR,RETURN|1)
        vm.cpu.emu_start(0x0801CF5D,RETURN+2,count=5000000)
        self.assertTrue(vm.held);self.assertEqual(vm.cpu.reg_read(UC_ARM_REG_R0),1)
        self.assertIsNone(vm.entered);self.assertEqual(vm.cpu.mem_read(0xC0000000,len(payload)),payload)
        self.assertEqual(vm.cpu.mem_read(0x20000000,len(payload)),before)
    def test_host_accepts_only_complete_matching_readback_and_cleanup(self):
        payload=b'fixed inert bytes';log='\n'.join(('STAGED_READBACK_HEADER_EXACT_BEFORE_BODY_READ',
            'STAGED_READBACK_FULL_PAYLOAD_EXACT_BEFORE_HANDOFF','STAGED_READBACK_NORMAL_APPLICATION_RESUMED',
            'STAGED_READBACK_DEBUG_RESTORED_NO_INSTALLER_EXECUTION'))
        with tempfile.TemporaryDirectory(dir=host.PRIVATE) as d:
            run=Path(d);(run/'staged-header.bin').write_bytes(staged(payload)[:24]);(run/'staged-payload.bin').write_bytes(payload)
            self.assertEqual(host.verify(run,log,payload)['bytes'],len(payload))
            with self.assertRaises(RuntimeError):host.verify(run,log+'\nSTAGED_READBACK_STOPPED_KEEP_POWER_AND_PICO_CONNECTED',payload)
            (run/'staged-payload.bin').write_bytes(payload+b'x')
            with self.assertRaises(RuntimeError):host.verify(run,log,payload)
    def test_default_and_missing_readiness_never_access_usb(self):
        with patch.object(host,'validate_preparation',return_value=(b'inert',{})),patch.object(host.proven,'probe_inventory',side_effect=AssertionError('USB')):
            self.assertEqual(host.main([]),0)
            with self.assertRaises(RuntimeError):host.main(['--execute'])

if __name__=='__main__':unittest.main(verbosity=2)
