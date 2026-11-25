"""Offline header-stop control flow and host failure/interpretation checks."""
from pathlib import Path
import struct
import unittest
from unittest.mock import patch

import spi_header_capture_host as host
from test_native_staged_loader import NativeBoot, STACK, RETURN, staged, inert_payload
from unicorn.arm_const import UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_R0


class NativeHeaderStop(NativeBoot):
    def __init__(self, data, failed=False):
        self.observed = None
        super().__init__(data, fail_offset=0 if failed else None)
        if failed:
            self.cpu.mem_write(0x200178AC, b'\xff' * 24)  # Stale buffer must not imply a successful read.

    def hook(self, cpu, address, size, user):
        if address == 0x0801CE1C:
            self.observed = (cpu.reg_read(UC_ARM_REG_R0), bytes(cpu.mem_read(0x200178AC,24)))
            cpu.emu_stop()
        else:
            super().hook(cpu,address,size,user)

    def capture_header(self):
        self.cpu.reg_write(UC_ARM_REG_SP,STACK); self.cpu.reg_write(UC_ARM_REG_LR,RETURN|1)
        self.cpu.emu_start(0x0801CF5D,RETURN+2,count=100000)
        assert self.observed is not None
        return self.observed


class HeaderTests(unittest.TestCase):
    def test_safe_breakpoint_proof_executes_only_the_first_boot_ldr(self):
        class FirstInstruction(NativeBoot):
            stopped=False
            def hook(self,cpu,address,size,user):
                if address==0x0801F166:
                    self.stopped=True;cpu.emu_stop()
                elif address!=0x0801F164:
                    raise AssertionError('Unexpected instruction before proof stop')
        vm=FirstInstruction(b'')
        vm.cpu.reg_write(UC_ARM_REG_SP,0x10000810)
        vm.cpu.emu_start(0x0801F165,0x0801F168,count=2)
        self.assertTrue(vm.stopped)
        self.assertEqual(vm.cpu.reg_read(UC_ARM_REG_R0),0x08002FF5)
        self.assertEqual(vm.reads,[])

    def test_native_stop_is_after_header_read_before_any_payload_read(self):
        data=staged(inert_payload())
        vm=NativeHeaderStop(data); result,header=vm.capture_header()
        self.assertEqual((result,header),(1,data[:24]))
        self.assertEqual(vm.reads,[(0,24)])
        self.assertIsNone(vm.entered)

    def test_selector_reads_new_flag_after_guard_and_reaches_header_before_payload(self):
        class SelectorStop(NativeHeaderStop):
            guarded = False
            def hook(self, cpu, address, size, user):
                if address == 0x0801CCBC:
                    assert int.from_bytes(cpu.mem_read(0x20000000,2),'little') == 0xB6B6
                    assert self.reads == []
                    self.guarded = True
                    cpu.mem_write(0x20000000, bytes(2))  # Host change at the held selector entry.
                elif address == 0x0801CDD4:
                    self.finish(1)  # Physical SPI initialization is a separate live gate.
                elif 0x0801CCBE <= address < 0x0801CD02 or 0x0801D17A <= address < 0x0801D182:
                    pass
                else:
                    super().hook(cpu,address,size,user)
        data=staged(inert_payload());vm=SelectorStop(data)
        vm.cpu.mem_write(0x20000000,struct.pack('<H',0xB6B6))
        vm.cpu.reg_write(UC_ARM_REG_SP,STACK);vm.cpu.reg_write(UC_ARM_REG_LR,RETURN|1)
        vm.cpu.emu_start(0x0801CCBD,RETURN+2,count=100000)
        self.assertTrue(vm.guarded)
        self.assertEqual(vm.observed,(1,data[:24]))
        self.assertEqual(vm.reads,[(0,24)])
        self.assertIsNone(vm.entered)

    def test_erased_header_classification_requires_successful_native_read(self):
        vm=NativeHeaderStop(b'\xff'*24); result,header=vm.capture_header()
        self.assertEqual(host.describe_header(header,bool(result))['classification'],
                         'ERASED_HEADER_NO_VALID_STAGED_INSTALLER')
        failed=NativeHeaderStop(b'\xff'*24,failed=True); result,header=failed.capture_header()
        self.assertEqual(host.describe_header(header,bool(result))['classification'],'READ_FAILED_CONTENTS_UNKNOWN')

    def test_non_erased_headers_require_preservation_even_when_invalid(self):
        for data in (staged(inert_payload())[:24],bytes(24)):
            self.assertEqual(host.describe_header(data,True)['classification'],
                             'NON_ERASED_HEADER_PRESERVE_BEFORE_OVERWRITE')

    def test_incomplete_capture_rejected(self):
        with self.assertRaises(ValueError):host.describe_header(bytes(23),True)

    def test_offline_default_and_missing_readiness_never_touch_usb(self):
        with patch.object(host,'validate_preparation',return_value={}),patch.object(host.proven,'probe_inventory',side_effect=AssertionError('USB access')):
            self.assertEqual(host.main([]),0)
            with self.assertRaises(ValueError):host.main(['--execute'])

    def test_command_runs_only_fixed_header_entry(self):
        cmd=host.command(host.ROOT/'example-run')
        self.assertIn('mower_spi_header_capture',cmd[-1])
        self.assertNotIn('mower_owner_auth',cmd[-1])
        self.assertNotIn('fw_phase',cmd[-1])


if __name__=='__main__':unittest.main(verbosity=2)
