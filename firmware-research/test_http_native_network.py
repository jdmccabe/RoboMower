"""Unchanged Main112.3 native network terminal events, executed offline.

Proxy replies are explicit synthetic inputs. The native response fragment and
state setter execute; callback posting is captured rather than RTOS-delivered.
These tests do not prove that the radio answers a disconnect of an idle socket.
"""
from pathlib import Path
import struct
import unittest
from test_wifi_native_link import IMAGE, RETURN, STACK, CALLBACK
from unicorn import Uc,UC_ARCH_ARM,UC_MODE_THUMB,UC_MODE_MCLASS,UC_HOOK_CODE,UC_PROT_READ,UC_PROT_EXEC
from unicorn import arm_const as ar

CONTEXT=0x20014000
PAYLOAD=0x20019000
REGS=(ar.UC_ARM_REG_R0,ar.UC_ARM_REG_R1,ar.UC_ARM_REG_R2,ar.UC_ARM_REG_R3)

class NativeNetwork:
    def __init__(self,state=2):
        self.cpu=c=Uc(UC_ARCH_ARM,UC_MODE_THUMB|UC_MODE_MCLASS)
        c.mem_map(0x08000000,0x200000);c.mem_write(0x08000000,IMAGE)
        c.mem_protect(0x08000000,0x200000,UC_PROT_READ|UC_PROT_EXEC)
        c.mem_map(0x20000000,0x60000)
        c.mem_write(CONTEXT,struct.pack('<IBxHI',2,1,31,CALLBACK|1))
        c.mem_write(CONTEXT+0xb8,struct.pack('<I',state));c.mem_write(PAYLOAD,bytes(16))
        self.events=[];self.requests=[];self.returned=False
        c.hook_add(UC_HOOK_CODE,self.hook)
    def reg(self,n):return self.cpu.reg_read(REGS[n])
    def finish(self,value=1):
        self.cpu.reg_write(ar.UC_ARM_REG_R0,value)
        self.cpu.reg_write(ar.UC_ARM_REG_PC,self.cpu.reg_read(ar.UC_ARM_REG_LR))
    def hook(self,c,a,n,u):
        if a==RETURN:self.returned=True;c.emu_stop();return
        if a==0x0803FA7C:self.finish();return  # Native diagnostic logger only.
        if a==0x080368E2:
            self.events.append((self.reg(0),self.reg(1),self.reg(2)))
            self.finish();return  # Capture post order, not actual task delivery.
        if a==0x08087EA8:
            assert self.reg(0)==2;self.finish(CONTEXT);return  # Exact socket lookup.
        if a==0x0806082C:
            self.requests.append((self.reg(0),self.reg(1)));self.finish();return
        allowed=((0x08087368,0x0808738A),(0x080875C2,0x080875CE),
                 (0x08087C2A,0x08087D10),(0x08087E52,0x08087E9E))
        assert any(lo<=a<hi for lo,hi in allowed),f'Unmodeled function {a:08X}'
    def run(self,start,*args,fragment=False):
        self.returned=False;c=self.cpu
        for r,v in zip(REGS,args):c.reg_write(r,v)
        c.reg_write(ar.UC_ARM_REG_SP,STACK);c.reg_write(ar.UC_ARM_REG_LR,RETURN|1)
        if fragment:
            # Exact stack shape at the selected native switch arm:12-byte
            # locals followed by r4-r11 and LR saved by the parent handler.
            c.mem_write(STACK+12,struct.pack('<9I',*([0]*8),RETURN|1))
            c.reg_write(ar.UC_ARM_REG_R4,CONTEXT);c.reg_write(ar.UC_ARM_REG_R5,31)
            c.reg_write(ar.UC_ARM_REG_R6,PAYLOAD)
        c.emu_start(start|1,RETURN+2,count=10000)
        assert self.returned,'Native handler exceeded instruction budget'
        assert c.reg_read(ar.UC_ARM_REG_SP)==STACK+(48 if fragment else 0)
    def state(self):return int.from_bytes(self.cpu.mem_read(CONTEXT+0xb8,4),'little')

class NativeNetworkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root=Path(__file__).resolve().parent
        baseline=(root/'../app/private/onboard/native-delivery-image.bin').resolve().read_bytes()
        current=(root/'private/logging-http-native-20261128/revision-02/pair-01/diagnostic/target-full.bin').read_bytes()
        for lo,hi in ((0x8730c,0x8738a),(0x875c2,0x875ce),(0x87bfa,0x87f50)):
            assert IMAGE[lo:hi]==baseline[lo:hi]==current[lo:hi],'Native network bytes differ'
    def test_disconnect_reply_posts_completion_then_idle_change(self):
        vm=NativeNetwork();vm.run(0x08087C2A,fragment=True)
        self.assertEqual(vm.events,[(0x01f20004,2,CALLBACK|1),(0x01f20006,2,CALLBACK|1)])
        self.assertEqual(vm.state(),0)
    def test_failed_connect_reply_posts_failure_then_idle_change(self):
        vm=NativeNetwork();vm.run(0x08087C5A,fragment=True)
        self.assertEqual(vm.events,[(0x01f20003,2,CALLBACK|1),(0x01f20006,2,CALLBACK|1)])
        self.assertEqual(vm.state(),0)
    def test_already_idle_disconnect_reply_has_completion_without_state_change(self):
        vm=NativeNetwork(0);vm.run(0x08087C2A,fragment=True)
        self.assertEqual(vm.events,[(0x01f20004,2,CALLBACK|1)])
        self.assertEqual(vm.state(),0)
    def test_already_idle_failed_reply_has_failure_without_state_change(self):
        vm=NativeNetwork(0);vm.run(0x08087C5A,fragment=True)
        self.assertEqual(vm.events,[(0x01f20003,2,CALLBACK|1)])
        self.assertEqual(vm.state(),0)
    def test_disconnect_request_does_not_complete_locally_even_when_idle(self):
        for state in (0,2):
            with self.subTest(state=state):
                vm=NativeNetwork(state);vm.run(0x08087368,2)
                self.assertEqual(vm.requests,[(31,0x213e4)])
                self.assertEqual(vm.events,[]);self.assertEqual(vm.state(),state)

if __name__=='__main__':unittest.main(verbosity=2)
