"""Offline Cortex-M worker execution with explicit modeled flash peripherals.

No hardware. Model checks register/range/cache/word-size invariants and tests
guard failures and retained-RAM restart inputs. It cannot establish voltage,
timing, real erase/program behavior or physical recovery.
"""
import copy
import struct
import unittest
import prepare_ram_flash_worker as worker
from unicorn import Uc,UC_ARCH_ARM,UC_MODE_THUMB,UC_MODE_MCLASS,UC_HOOK_CODE,UC_HOOK_MEM_READ,UC_HOOK_MEM_WRITE
from unicorn import arm_const as ar
from unicorn.arm_const import UC_ARM_REG_SP

FLASH=0x08000000
BASELINE=worker.BASELINE.read_bytes()


class FlashVM:
    def __init__(self,payload,flash=BASELINE,fault=None,stop_validated=False):
        c=self.cpu=Uc(UC_ARCH_ARM,UC_MODE_THUMB|UC_MODE_MCLASS)
        c.mem_map(FLASH,0x200000);c.mem_write(FLASH,flash)
        c.mem_map(worker.RAM,0x50000);c.mem_write(worker.RAM,payload)
        c.mem_map(0x40023000,0x1000);c.mem_map(0x40002000,0x2000)
        c.mem_map(0xE000E000,0x1000);c.mem_map(0xE0042000,0x1000)
        c.mem_map(0x1FFF7000,0x1000)
        self.regs={0xE0042000:0x10006434,0x1FFF7A22:2048,0x40023C14:0x0FFFAAED,0x40023C18:0x0FFF0000,
                   0x40023C00:0x705,0x40023C10:0x80000000,0x40023830:0,0x40002C00:0,0x40002C04:0x7F,0xE000ED0C:0}
        if fault=='identity':self.regs[0xE0042000]=0
        if fault=='protection':self.regs[0x40023C14]=0
        self.payload=payload;self.fault=fault;self.stop_validated=stop_validated
        self.phase=0;self.outcome=None;self.erases=[];self.programs=[];self.crc=0xFFFFFFFF
        self.busy=0;self.sr=0;self.key_state=0;self.pending=None;self.validation_snapshot=None
        self.timeout_shortened=False;self.watchdog_refreshes=0
        self.timeout_tick=None
        if fault=='busy_timeout':
            from capstone import Cs,CS_ARCH_ARM,CS_MODE_THUMB,CS_MODE_MCLASS
            for instruction in Cs(CS_ARCH_ARM,CS_MODE_THUMB|CS_MODE_MCLASS).disasm(payload[8:worker.FAULT-worker.RAM],worker.RAM+8):
                if instruction.mnemonic.startswith('subs') and instruction.op_str=='ip, ip, #1':self.timeout_tick=instruction.address;break
            assert self.timeout_tick is not None
        c.hook_add(UC_HOOK_CODE,self.code)
        c.hook_add(UC_HOOK_MEM_READ,self.read)
        c.hook_add(UC_HOOK_MEM_WRITE,self.write)
        c.reg_write(UC_ARM_REG_SP,worker.STACK)

    def code(self,cpu,address,size,user):
        if self.pending is not None:
            dest,data=self.pending;cpu.mem_write(dest,data);self.pending=None
        if address==worker.FAULT:
            self.outcome='fault';cpu.emu_stop();return
        if self.fault=='busy_timeout' and self.erases and address==self.timeout_tick and not self.timeout_shortened:
            # Simulate the already elapsed iteration budget without changing
            # the candidate code or waiting268 million modeled polling loops.
            cpu.reg_write(ar.UC_ARM_REG_R12,1);self.timeout_shortened=True
        if self.stop_validated and self.phase==2:
            # Copy architectural values only, avoiding emulator-private NVIC
            # state or pointers in cross-instance context_restore.
            names=['CONTROL','PSP','MSP','SP','LR','XPSR','PRIMASK']+[f'R{i}' for i in range(13)]
            registers={getattr(ar,'UC_ARM_REG_'+n):cpu.reg_read(getattr(ar,'UC_ARM_REG_'+n)) for n in names}
            registers[ar.UC_ARM_REG_PC]=address
            self.validation_snapshot=(registers,bytes(cpu.mem_read(worker.RAM,0x50000)),copy.deepcopy(self.regs),self.crc)
            self.outcome='validated';cpu.emu_stop();return
        assert worker.RAM+8<=address<worker.STATUS,hex(address)

    def read(self,cpu,access,address,size,value,user):
        if FLASH<=address<FLASH+0x200000:
            assert self.busy==0,'Read flash while a modeled operation is busy'
        if address==0x40023C0C:
            stuck=self.fault=='busy_timeout' and bool(self.erases)
            status=self.sr|(0x10000 if self.busy or stuck else 0)
            if self.busy and not stuck:self.busy-=1
            cpu.mem_write(address,struct.pack('<I',status))
        elif address==0x40023000:
            assert self.regs[0x40023830]&0x1000
            cpu.mem_write(address,struct.pack('<I',self.crc))
        elif address in self.regs:
            if address==0x40002C00 and self.fault=='active_wwdg':
                count=(self.regs[address]&0x7F)-1
                assert count>0x40,'Modeled window watchdog expired'
                self.regs[address]=0x80|count
            cpu.mem_write(address,self.regs[address].to_bytes(size,'little'))

    def write(self,cpu,access,address,size,value,user):
        if worker.RAM<=address<worker.RAM+0x50000:
            if address==worker.STATUS:self.phase=value
            return
        if FLASH<=address<FLASH+0x200000:
            assert size==2 and address%2==0 and self.busy==0
            assert any(FLASH+off<=address<FLASH+off+worker.SECTOR_BYTES for _,off in worker.SECTORS),'Write outside fixed sectors'
            assert self.regs[0x40023C10]==0x101,'Wrong/locked program mode'
            assert not self.regs[0x40023C00]&0x600,'Programming with ART caches enabled'
            before=bytes(cpu.mem_read(address,2));new=(int.from_bytes(before,'little')&value).to_bytes(2,'little')
            if self.fault=='program_error' and not self.programs:self.sr|=0x80
            if self.fault=='silent_drop' and not self.programs:new=before
            self.pending=(address,new);self.programs.append(address);self.busy=2
            return
        assert size==4,'Unexpected peripheral width'
        if address==0x40023008:
            assert value==1 and self.regs[0x40023830]&0x1000;self.crc=0xFFFFFFFF
        elif address==0x40023000:
            assert self.regs[0x40023830]&0x1000;self.crc=worker.crc_word(self.crc,value)
        elif address==0x40023C04:
            if self.key_state==0 and value==0x45670123:self.key_state=1
            elif self.key_state==1 and value==0xCDEF89AB:
                if self.fault!='unlock':self.regs[0x40023C10]&=~0x80000000
                self.key_state=0
            else:raise AssertionError('Unexpected flash key sequence')
        elif address==0x40023C00:
            assert not(value&0x1800 and value&0x600),'Cache reset while enabled'
            self.regs[address]=value
        elif address==0x40023C0C:
            assert value&~0x1F3==0;self.sr&=~value
        elif address==0x40023C10:
            assert self.busy==0,'Control changed while busy'
            assert not value&(4|0x8000),'Mass erase forbidden'
            if value&0x10000:
                assert not self.regs[address]&0x80000000 and not self.regs[0x40023C00]&0x600
                assert value in (0x10132,0x101DA),'Unexpected sector/parallelism'
                off=0x40000 if value==0x10132 else 0x1E0000
                cpu.mem_write(FLASH+off,b'\xff'*worker.SECTOR_BYTES);self.erases.append(off);self.busy=2
                if self.fault=='erase_error':self.sr|=0x10
                self.regs[address]=value&~0x10000
            else:
                assert value in (0,0x101,0x80000000),'Unexpected control value'
                self.regs[address]=value
        elif address==0x40023830:self.regs[address]=value
        elif address==0x40003000:assert value==0xAAAA
        elif address==0x40002C00:
            assert value==0xFF
            if self.fault=='active_wwdg':assert 0x40<(self.regs[address]&0x7F)<(self.regs[0x40002C04]&0x7F)
            self.watchdog_refreshes+=1;self.regs[address]=value
        elif address==0xE000ED0C:
            assert value==0x05FA0004 and self.busy==0 and self.regs[0x40023C10]==0x80000000
            assert self.phase==10 and self.flag()==0xB6B6
            self.outcome='reset';cpu.emu_stop()
        else:raise AssertionError('Unexpected peripheral/option/protection write '+hex(address))

    def flag(self):return int.from_bytes(self.cpu.mem_read(worker.RAM,2),'little')
    def run(self):
        self.cpu.emu_start(worker.RAM+9,worker.STATUS,count=50_000_000)
        assert self.outcome,'Worker exceeded offline instruction budget'
        return self.outcome
    def continue_snapshot(self,snapshot):
        registers,ram,regs,crc=snapshot;self.cpu.mem_write(worker.RAM,ram)
        for register,value in registers.items():self.cpu.reg_write(register,value)
        self.regs=copy.deepcopy(regs);self.crc=crc;self.phase=2
        if self.fault=='active_wwdg':self.regs[0x40002C00]=0xE0;self.regs[0x40002C04]=0x70
        from unicorn.arm_const import UC_ARM_REG_PC
        self.cpu.emu_start(self.cpu.reg_read(UC_ARM_REG_PC)|1,worker.STATUS,count=50_000_000)
        assert self.outcome;return self.outcome


class WorkerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.target=worker.diagnostic(BASELINE);cls.payload,cls.meta=worker.build(BASELINE,cls.target)
        vm=FlashVM(cls.payload,stop_validated=True)
        assert vm.run()=='validated' and not vm.erases and not vm.programs
        cls.snapshot=vm.validation_snapshot

    def test_fixed_layout_and_native_application_footer(self):
        from test_wifi_transport_patch import boot_validator
        self.assertLessEqual(len(self.payload),327656)
        self.assertEqual(len(self.payload),0x41000)
        self.assertEqual(boot_validator(BASELINE),1);self.assertEqual(boot_validator(self.target),1)

    def test_crc_word_table_matches_independent_bit_algorithm(self):
        c=0xFFFFFFFF
        for word in (0,0x12345678,0xFFFFFFFF,0xA55A8FC0):
            expected=c^word
            for _ in range(32):expected=((expected<<1)^(0x04C11DB7 if expected&0x80000000 else 0))&0xFFFFFFFF
            self.assertEqual(worker.crc_word(c,word),expected);c=expected

    def test_programs_only_two_sectors_footer_last_and_resets_after_exact_verify(self):
        vm=FlashVM(self.payload);self.assertEqual(vm.continue_snapshot(self.snapshot),'reset')
        self.assertEqual(vm.erases,[0x40000,0x1E0000]);self.assertEqual(vm.cpu.mem_read(FLASH,0x200000),self.target)
        self.assertEqual(vm.flag(),0xB6B6);self.assertEqual(vm.regs[0x40023C00],0x705)

    def test_wrong_target_or_protection_never_unlocks_or_erases(self):
        for fault in ('identity','protection'):
            vm=FlashVM(self.payload,fault=fault);self.assertEqual(vm.run(),'fault')
            self.assertFalse(vm.erases or vm.programs);self.assertNotEqual(vm.flag(),0xB6B6)

    def test_changed_outside_flash_or_package_data_is_rejected_before_unlock(self):
        for location,code in (('outside',5),('payload',6)):
            with self.subTest(location=location):
                vm=FlashVM(self.payload)
                address=FLASH+0x100 if location=='outside' else worker.DATA+0x100
                old=bytes(vm.cpu.mem_read(address,1));vm.cpu.mem_write(address,bytes([old[0]^1]))
                self.assertEqual(vm.run(),'fault');self.assertEqual(vm.phase,0x80000000|code)
                self.assertFalse(vm.erases or vm.programs);self.assertEqual(vm.key_state,0)

    def test_controller_and_verification_failures_preserve_reload_flag(self):
        # Reuse only the exact native validation checkpoint. Code, payload and
        # outside-sector flash are unchanged; faults begin after these guards.
        for fault in ('unlock','erase_error','program_error','silent_drop'):
            with self.subTest(fault=fault):
                vm=FlashVM(self.payload,fault=fault);self.assertEqual(vm.continue_snapshot(self.snapshot),'fault')
                self.assertNotEqual(vm.flag(),0xB6B6)
                self.assertTrue(vm.phase&0x80000000)

    def test_retained_partial_target_input_rolls_forward(self):
        partial=bytearray(BASELINE);partial[0x40000:0x60000]=b'\xff'*worker.SECTOR_BYTES
        partial[0x40000:0x40100]=self.target[0x40000:0x40100]
        vm=FlashVM(self.payload,bytes(partial));self.assertEqual(vm.continue_snapshot(self.snapshot),'reset')
        self.assertEqual(vm.cpu.mem_read(FLASH,0x200000),self.target)

    def test_completed_target_is_verified_without_erasing_again(self):
        vm=FlashVM(self.payload,self.target);self.assertEqual(vm.continue_snapshot(self.snapshot),'reset')
        self.assertFalse(vm.erases or vm.programs)

    def test_restore_package_returns_to_exact_current_baseline(self):
        payload,_=worker.build(BASELINE,BASELINE)
        vm=FlashVM(payload,self.target);self.assertEqual(vm.run(),'reset')
        self.assertEqual(vm.erases,[0x40000,0x1E0000]);self.assertEqual(vm.cpu.mem_read(FLASH,0x200000),BASELINE)

    def test_busy_timeout_parks_without_reset_or_normal_app_flag(self):
        vm=FlashVM(self.payload,fault='busy_timeout');self.assertEqual(vm.continue_snapshot(self.snapshot),'fault')
        self.assertEqual(vm.phase,0x80000009);self.assertTrue(vm.timeout_shortened)
        self.assertFalse(vm.programs);self.assertNotEqual(vm.flag(),0xB6B6)

    def test_active_window_watchdog_refresh_is_only_inside_its_window(self):
        vm=FlashVM(self.payload,fault='active_wwdg');self.assertEqual(vm.continue_snapshot(self.snapshot),'reset')
        self.assertGreater(vm.watchdog_refreshes,1)

if __name__=='__main__':unittest.main(verbosity=2)
