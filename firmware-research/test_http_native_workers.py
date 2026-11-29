"""Exact7/23 update/restore, real ARM worker and native loader; offline only.

MMIO/SPI/peripheral time is modeled. No keys, signatures or physical flash. The
legacy6/23 and5/23 tests remain unchanged and cannot qualify this geometry.
"""
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import struct
from types import SimpleNamespace
import unittest
import http_native_workers as package
from test_ram_flash_worker import FlashVM,FLASH
from unicorn import Uc,UC_ARCH_ARM,UC_MODE_THUMB,UC_MODE_MCLASS,UC_HOOK_CODE
from unicorn import arm_const as ar
ROOT=Path(__file__).resolve().parent
PAIR=os.environ.get('RML_NATIVE_PAIR')

def sealed(mode):
    if mode not in ('diagnostic','restore'):raise ValueError('Only fixed modes allowed.')
    root=Path(PAIR).resolve();assert root.is_relative_to((ROOT/'private').resolve())
    m=json.loads((root/'manifest.json').read_bytes())
    for name,digest in m['source_sha256'].items():assert sha256((ROOT.parent/name).read_bytes()).hexdigest()==digest,name
    row=m['packages'][mode];folder=root/mode
    raw=(folder/row['payload_filename']).read_bytes();before=(folder/'expected-before.bin').read_bytes();target=(folder/'target-full.bin').read_bytes()
    assert len(raw)==266240 and sha256(raw).hexdigest()==row['sha256']
    assert sha256(before).hexdigest()==row['expected_before_sha256']
    assert sha256(target).hexdigest()==row['target_sha256']
    assert raw[0x1000:]==b''.join(target[off:off+0x20000] for _,off in package.SECTORS)
    return raw,row,before,target

class HttpFlashVM(FlashVM):
    def __init__(self,payload,image,**options):super().__init__(payload,image,**options)
    def write(self,c,access,address,size,value,user):
        if FLASH<=address<FLASH+0x200000:
            assert size==2 and address%2==0 and not self.busy
            assert any(FLASH+off<=address and address+size<=FLASH+off+0x20000 for _,off in package.SECTORS)
            assert self.regs[0x40023C10]==0x101 and not self.regs[0x40023C00]&0x600
            old=bytes(c.mem_read(address,2));new=(int.from_bytes(old,'little')&value).to_bytes(2,'little')
            if self.fault=='program_error' and not self.programs:self.sr|=0x80
            if self.fault=='silent_drop' and not self.programs:new=old
            self.pending=(address,new);self.programs.append(address);self.busy=2;return
        if address==0x40023C10 and value&0x10000:
            assert size==4 and not self.busy and not self.regs[address]&0x80000000
            assert not self.regs[0x40023C00]&0x600 and not value&(4|0x8000)
            assert value in (0x1013A,0x101DA)
            off=0x60000 if value==0x1013A else 0x1E0000
            c.mem_write(FLASH+off,b'\xff'*0x20000);self.erases.append(off);self.busy=2
            if self.fault=='erase_error':self.sr|=0x10
            self.regs[address]=value&~0x10000;return
        super().write(c,access,address,size,value,user)

@unittest.skipUnless(PAIR,'Set exact RML_NATIVE_PAIR private path')
class NativeHttpWorkerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.payload,cls.meta,cls.before,cls.target=sealed('diagnostic')
        cls.baseline=package.patch.BASELINE.read_bytes()
        cls.restore,cls.restore_meta,_,_=sealed('restore')
        vm=HttpFlashVM(cls.payload,cls.before,stop_validated=True)
        assert vm.run()=='validated' and not vm.erases and not vm.programs
        cls.snapshot=vm.validation_snapshot
    def test_layout_and_exact_matching_restore_cover_sector7_hooks(self):
        self.assertEqual([r['sector'] for r in self.meta['sectors']],[7,23])
        self.assertEqual(self.restore[0x1000:0x21000],self.baseline[0x60000:0x80000])
        self.assertEqual(self.restore[0x21000:],self.baseline[0x1E0000:])
        self.assertEqual(self.before[:0x60000],self.target[:0x60000])
        self.assertEqual(self.before[0x80000:0x1E0000],self.target[0x80000:0x1E0000])
        self.assertEqual(self.before[0x1F0400:0x1F0440],self.target[0x1F0400:0x1F0440])
    def test_exact_program_and_footer_last_then_reset(self):
        vm=HttpFlashVM(self.payload,self.before);self.assertEqual(vm.continue_snapshot(self.snapshot),'reset')
        self.assertEqual(vm.erases,[0x1E0000])
        self.assertEqual(bytes(vm.cpu.mem_read(FLASH,0x200000)),self.target)
        self.assertEqual(vm.flag(),0xB6B6);self.assertEqual(vm.regs[0x40023C00],0x705)
    def test_device_protection_outside_crc_and_payload_guards_precede_unlock(self):
        for fault in ('identity','protection'):
            vm=HttpFlashVM(self.payload,self.before,fault=fault);self.assertEqual(vm.run(),'fault')
            self.assertFalse(vm.erases or vm.programs)
        for address,phase in ((FLASH+0x40010,5),(0x20001100,6)):
            vm=HttpFlashVM(self.payload,self.before);old=vm.cpu.mem_read(address,1)[0];vm.cpu.mem_write(address,bytes([old^1]))
            self.assertEqual(vm.run(),'fault');self.assertEqual(vm.phase,0x80000000|phase)
            self.assertFalse(vm.erases or vm.programs);self.assertEqual(vm.key_state,0)
    def test_flash_failures_never_mark_application_ready(self):
        for fault in ('unlock','erase_error','program_error','silent_drop','busy_timeout'):
            vm=HttpFlashVM(self.payload,self.before,fault=fault)
            self.assertEqual(vm.continue_snapshot(self.snapshot),'fault')
            self.assertNotEqual(vm.flag(),0xB6B6);self.assertTrue(vm.phase&0x80000000)
    def test_retained_partial_sector7_rolls_forward(self):
        partial=bytearray(self.before);partial[0x60000:0x80000]=b'\xff'*0x20000
        partial[0x60000:0x60100]=self.target[0x60000:0x60100]
        vm=HttpFlashVM(self.payload,bytes(partial));self.assertEqual(vm.continue_snapshot(self.snapshot),'reset')
        self.assertEqual(bytes(vm.cpu.mem_read(FLASH,0x200000)),self.target)
    def test_already_complete_target_skips_erases(self):
        vm=HttpFlashVM(self.payload,self.target);self.assertEqual(vm.continue_snapshot(self.snapshot),'reset')
        self.assertFalse(vm.erases or vm.programs)
    def test_exact_restore_returns_the_entire_baseline(self):
        vm=HttpFlashVM(self.restore,self.target);self.assertEqual(vm.run(),'reset')
        self.assertEqual(vm.erases,[0x60000,0x1E0000])
        self.assertEqual(sha256(bytes(vm.cpu.mem_read(FLASH,0x200000))).hexdigest(),package.patch.BASE_SHA)
    def test_original_entry_trampolines_preserve_registers_flags_and_stack(self):
        regs=[getattr(ar,'UC_ARM_REG_R'+str(i)) for i in range(13)]+[ar.UC_ARM_REG_SP,ar.UC_ARM_REG_LR,ar.UC_ARM_REG_XPSR]
        def execute(image,start,end):
            c=Uc(UC_ARCH_ARM,UC_MODE_THUMB|UC_MODE_MCLASS);c.ctl_set_cpu_model(ar.UC_CPU_ARM_CORTEX_M4)
            c.mem_map(FLASH,0x200000);c.mem_write(FLASH,image);c.mem_map(0x20040000,0x10000)
            c.mem_write(0x2004E800,b'\xa5'*0x800)
            for i,reg in enumerate(regs[:13]):c.reg_write(reg,0x12340000+i)
            c.reg_write(ar.UC_ARM_REG_R0,2);c.reg_write(ar.UC_ARM_REG_SP,0x2004F000)
            c.reg_write(ar.UC_ARM_REG_LR,0x08020101);c.reg_write(ar.UC_ARM_REG_XPSR,0x01000000)
            stopped=[]
            def stop(cpu,address,size,user):
                if address==end:stopped.append(True);cpu.emu_stop()
            c.hook_add(UC_HOOK_CODE,stop);c.emu_start(start|1,end+4,count=8)
            assert stopped
            return [c.reg_read(reg) for reg in regs],bytes(c.mem_read(0x2004E800,0x800))
        for at,name,trampoline in package.patch.HOOKS:
            if trampoline is not None:
                with self.subTest(name=name):self.assertEqual(execute(self.baseline,at,at+4),execute(self.target,trampoline,at+4))

# Reuse the existing actual native loader with the new exact private pair.
spec=importlib.util.spec_from_file_location('_http_native_loader_fixture',ROOT/'test_stock_wifi_service_loader.py')
loader=importlib.util.module_from_spec(spec);spec.loader.exec_module(loader)
loader.package=SimpleNamespace(build=sealed)
@unittest.skipUnless(PAIR,'Set exact RML_NATIVE_PAIR private path')
class NativeHttpLoaderTests(loader.StockWifiLoaderTests):
    pass

if __name__=='__main__':unittest.main(verbosity=2)
