"""Offline log classification and execution of the native config-cycle branch."""
import gzip
import hashlib
import json
from pathlib import Path
import struct
import tempfile
import unittest
import startup_config_cycle as cycle
from test_native_staged_loader import NativeBoot,STACK,RETURN
from unicorn.arm_const import UC_ARM_REG_SP,UC_ARM_REG_LR,UC_ARM_REG_R0,UC_ARM_REG_R2

class NativeConfigCycle(NativeBoot):
    def __init__(self,old,new):
        self.cycles=[];self.lines=[];super().__init__(b'')
        pointer=struct.unpack('<I',bytes(self.cpu.mem_read(0x08053464,4)))[0]
        self.cpu.mem_write(pointer+0x15,bytes([old]))
        self.cpu.mem_write(0x2003e680,bytes(2))
        self.new=new
    def hook(self,cpu,address,size,user):
        if address in (0x080530D4,0x08053174,RETURN):cpu.emu_stop()
        elif address==0x0803FA7C:self.lines.append(cpu.reg_read(UC_ARM_REG_R2));self.finish(0)
        elif address==0x080368E2:self.finish(1)
        elif address==0x0803EC44:self.cycles.append(cpu.reg_read(UC_ARM_REG_R0))
        elif not (0x080530A8<=address<0x080530D4 or 0x0803EC44<=address<0x0803EC70):raise AssertionError(hex(address))
    def run(self):
        self.cpu.reg_write(UC_ARM_REG_SP,STACK);self.cpu.reg_write(UC_ARM_REG_LR,RETURN|1);self.cpu.reg_write(UC_ARM_REG_R0,self.new)
        self.cpu.emu_start(0x080530A9,RETURN+2,count=1000)
        return bytes(self.cpu.mem_read(0x2003e680,2))

class NativeTests(unittest.TestCase):
    def test_auto_config_to_idle_requests_three_second_power_cycle(self):
        vm=NativeConfigCycle(5,0);self.assertEqual(vm.run(),b'\3\1')
        self.assertEqual(vm.cycles,[3]);self.assertIn(941,vm.lines);self.assertIn(461,vm.lines)
    def test_other_transitions_do_not_request_that_cycle(self):
        for old,new in ((0,0),(0,5),(4,0)):
            vm=NativeConfigCycle(old,new);self.assertEqual(vm.run(),b'\0\0');self.assertEqual(vm.cycles,[])

class Classifier(unittest.TestCase):
    def check(self,lines,checks=12,corrupt=False):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent/'private') as tmp:
            run=Path(tmp);content=gzip.compress(('\n'.join(lines)+'\n').encode());name='LogMultiFile/debug_1.log.gzip'
            (run/name.replace('/','__')).write_bytes(content)
            record={'stable_version_checks':checks,'downloaded_logs':[{'name':name,'bytes':len(content),'sha256':'bad' if corrupt else hashlib.sha256(content).hexdigest()}]}
            return cycle.classify(run,record)
    def known(self):return ['t/5/D/InstallerResult.c/109/^1',*[f't/10/D{needle}'+('4' if kind=='shutdown_countdown' else '') for kind,needle in cycle.CHAIN],'t/5/D/InstallerResult.c/109/^1']
    def test_exact_ordered_cycle_is_recognized(self):self.assertEqual(self.check(self.known())['kind'],'AUTO_CONFIG_THREE_SECOND_POWER_CYCLE')
    def test_missing_or_misordered_events_and_third_boot_are_refused(self):
        good=self.known()
        for lines in (good[:2]+good[3:],good[:2]+[good[3],good[2]]+good[4:],good+[good[-1]]):
            self.assertFalse(cycle.accepted(self.check(lines)))
    def test_changed_capture_or_unstable_minute_is_refused(self):
        with self.assertRaises(ValueError):self.check(self.known(),corrupt=True)
        self.assertFalse(cycle.accepted(self.check(self.known(),checks=2)))

if __name__=='__main__':unittest.main(verbosity=2)
