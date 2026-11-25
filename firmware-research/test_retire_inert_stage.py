"""Native invalidation scope and one-shot RPC framing, offline only."""
import struct
import unittest
import tempfile
import time
import os
import json
from pathlib import Path
from unittest.mock import patch
from test_native_owner_staging import ExtractionVM
from test_native_staged_loader import staged
from test_native_owner_staging import PAYLOAD
from unicorn.arm_const import UC_ARM_REG_R0,UC_ARM_REG_R1
from ble_status import frame
import retire_inert_stage as host

class InvalidationVM(ExtractionVM):
    def __init__(self,fail=False):super().__init__();self.fail=fail;self.spi[:len(PAYLOAD)+24]=staged(PAYLOAD)
    def hook(self,cpu,address,size,user):
        if 0x0805E796<=address<0x0805E79E:pass
        elif address==0x080646FC:
            assert cpu.reg_read(UC_ARM_REG_R0)==0 and cpu.reg_read(UC_ARM_REG_R1)==280
            self.storage_calls.append(('erase',0,280))
            if not self.fail:self.spi[:4096]=b'\xff'*4096
            self.finish(0 if self.fail else 1)
        else:super().hook(cpu,address,size,user)

class NativeInvalidationTests(unittest.TestCase):
    def test_native_invalidation_only_erases_reserved_header_area(self):
        vm=InvalidationVM();outside=bytes(vm.spi[4096:]);self.assertEqual(vm.run(0x0805E796),1)
        self.assertEqual(vm.storage_calls,[('erase',0,280)]);self.assertEqual(vm.spi[:24],b'\xff'*24)
        self.assertEqual(vm.spi[4096:],outside);self.assertFalse(vm.settings)
    def test_native_erase_failure_is_reported(self):
        vm=InvalidationVM(True);self.assertEqual(vm.run(0x0805E796),0)
        self.assertEqual(vm.storage_calls,[('erase',0,280)])
    def test_offline_default_never_calls_hardware(self):
        with patch.object(host,'preparation',return_value=(b'inert',{})),patch.object(host,'execute',side_effect=AssertionError('Hardware')):
            self.assertEqual(host.main([]),0)
            with self.assertRaises(ValueError):host.main(['--execute'])
    def test_recent_result_file_cannot_authorize_old_stage_bytes(self):
        log='\n'.join(('STAGED_READBACK_HEADER_EXACT_BEFORE_BODY_READ','STAGED_READBACK_FULL_PAYLOAD_EXACT_BEFORE_HANDOFF',
            'STAGED_READBACK_NORMAL_APPLICATION_RESUMED','STAGED_READBACK_DEBUG_RESTORED_NO_INSTALLER_EXECUTION'))
        with tempfile.TemporaryDirectory(dir=host.PRIVATE) as directory:
            run=Path(directory);(run/'openocd.log').write_text(log)
            (run/'staged-header.bin').write_bytes(staged(PAYLOAD)[:24]);(run/'staged-payload.bin').write_bytes(PAYLOAD)
            record={'status':'SIGNED_INERT_STAGE_FULL_READBACK_VERIFIED_NORMAL_APP_RESTORED_NOT_EXECUTED','native_exit_code':0,'log_sha256':host.rb.header.sha(run/'openocd.log')}
            (run/'result.json').write_text(json.dumps(record));host.owned_readback(run,PAYLOAD)
            stamp=time.time()-130;os.utime(run/'staged-payload.bin',(stamp,stamp))
            (run/'result.json').write_text(json.dumps(record))
            with self.assertRaises(ValueError):host.owned_readback(run,PAYLOAD)

class RetirementProtocolTests(unittest.IsolatedAsyncioTestCase):
    async def test_exact_no_argument_invalidation_is_one_shot(self):
        s=host.RetirementSession(None);sent=[]
        async def exchange(packet,predicate):
            sent.append(packet);response=frame(s.channel,b'\1\xaf'+struct.pack('<HHBH',4842,2,0,0))
            assert predicate(response);return response
        s.exchange=exchange
        self.assertEqual(await s.clear_once(),(0,b''))
        self.assertEqual(sent[0][12:18],struct.pack('<HHH',4842,2,0))
        with self.assertRaises(ValueError):await s.clear_once()
        self.assertEqual(len(sent),1)

if __name__=='__main__':unittest.main(verbosity=2)
