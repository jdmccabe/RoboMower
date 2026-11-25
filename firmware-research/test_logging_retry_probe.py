"""Current-image ARM diagnostics with native getters; no RTOS, radio or mower."""
import json
import os
from pathlib import Path
import struct
import unittest
from unittest.mock import patch as mock_patch

import prepare_logging_network_trace as trace
from test_logging_owner import OwnerVM,CTX,NET,LOG,OWNER
from test_logging_collector import Maintenance
import prepare_logging_collector as collector
from onboard_logger import inspect_bindings as native
from unicorn import arm_const as arm

BUILD=os.environ.get('OWNER_NETWORK_TRACE_BUILD')
old_stub=OwnerVM.stub

def string(cpu,pointer):
    raw=bytearray()
    for n in range(128):
        b=bytes(cpu.mem_read(pointer+n,1))
        if b==b'\0':return raw.decode('ascii')
        raw.extend(b)
    raise AssertionError('Unbounded diagnostic string')

def traced_stub(self,cpu,address,size,user):
    if address==LOG and string(cpu,cpu.reg_read(arm.UC_ARM_REG_R1))=='RoboMowerNet.c':
        assert cpu.reg_read(arm.UC_ARM_REG_R0)==0
        assert cpu.reg_read(arm.UC_ARM_REG_R2)==1
        assert string(cpu,cpu.reg_read(arm.UC_ARM_REG_R3))=='^%u^%u^%u^%u^%u^%u^%u'
        self.trace_rows.append(struct.unpack('<7I',bytes(cpu.mem_read(cpu.reg_read(arm.UC_ARM_REG_SP),28))))
        cpu.reg_write(arm.UC_ARM_REG_PC,cpu.reg_read(arm.UC_ARM_REG_LR));return
    old_stub(self,cpu,address,size,user)

class ReadOnly(OwnerVM):
    def write(self,*args):return native.NativeFixture.write(self,*args)

class Integrated(Maintenance):
    net=staticmethod(OwnerVM.net)
    u32,set_state,net_state,owners=OwnerVM.u32,OwnerVM.set_state,OwnerVM.net_state,OwnerVM.owners
    def __init__(self,image,cycle=12,role=3):
        super().__init__(image,0,level=role)
        self.cpu.mem_write(collector.CONTEXT+0xE30,struct.pack('<I',cycle))
        OwnerVM.setup(self);self.trace_rows=[]
    def write(self,cpu,access,address,size,value,user):
        if 0xC0000000<=address and address+size<=0xC0001000:return
        if NET<=address and address+size<=NET+0x1000:return
        super().write(cpu,access,address,size,value,user)

@unittest.skipUnless(BUILD,'Set OWNER_NETWORK_TRACE_BUILD to the compiled private build')
class TraceChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw,cls.build=trace.artifact(BUILD);cls.before=trace.BASELINE.read_bytes()
        cls.image=trace.candidate(cls.before,BUILD);cls.entry=cls.build['symbols']['rmn_retry_trace']

    def test_only_shim_annex_footer_change_no_rpc_security_or_owner_code_change(self):
        allowed=set(range(trace.SHIM-native.BASE,trace.SHIM_END-native.BASE))
        allowed|=set(range(trace.LOW-native.BASE,trace.LOW-native.BASE+len(self.raw)))|set(range(0x1fff04,0x1fff10))
        self.assertTrue(all(n in allowed for n,(a,b) in enumerate(zip(self.before,self.image)) if a!=b))
        self.assertEqual(self.before[0x1ea800:0x1ec000],self.image[0x1ea800:0x1ec000])
        self.assertEqual(self.before[0x1f0400:0x1f0440],self.image[0x1f0400:0x1f0440])
        self.assertEqual(self.before[0x24000:0x27000],self.image[0x24000:0x27000])
        self.assertFalse(self.build['sections'].get('.bss',{}).get('bytes',0))
        self.assertFalse(self.build['sections'].get('.data',{}).get('bytes',0))

    def test_read_only_probe_logs_exact_packed_fields_without_backend_or_socket_writes(self):
        with mock_patch.object(OwnerVM,'stub',traced_stub):
            vm=ReadOnly(self.image);vm.trace_rows=[]
            before=(bytes(vm.cpu.mem_read(CTX,0x100)),bytes(vm.cpu.mem_read(vm.net(1),0xdc)))
            vm.call(self.entry,12,0)
            self.assertEqual(vm.trace_rows,[(12,0,0x01000001,0x00010001,0,0,0)])
            self.assertEqual(before,(bytes(vm.cpu.mem_read(CTX,0x100)),bytes(vm.cpu.mem_read(vm.net(1),0xdc))))
            self.assertEqual(vm.calls,[])

    def test_tls_external_flags_and_lease_blockers_are_independent(self):
        for tls in (0,1):
            for external in (0,1):
                with mock_patch.object(OwnerVM,'stub',traced_stub):
                    vm=ReadOnly(self.image);vm.trace_rows=[];vm.owners(OWNER,0x258)
                    vm.cpu.mem_write(vm.net(1)+0xd9,bytes([tls]));vm.cpu.mem_write(vm.net(1)+0xdb,bytes([external]))
                    vm.call(self.entry,24,1);row,=vm.trace_rows
                    self.assertEqual(row[3],0x00010001|(tls<<24))
                    self.assertEqual(row[4],0x101)
                    self.assertEqual(row[5],3|(tls<<9));self.assertEqual(row[6],external)
                    self.assertEqual(vm.calls,[])

    def test_out_of_cadence_and_bad_phase_do_nothing(self):
        for cycle,phase in ((0,0),(1,0),(11,1),(13,0),(12,2),(12,0xffffffff)):
            with mock_patch.object(OwnerVM,'stub',traced_stub):
                vm=ReadOnly(self.image);vm.trace_rows=[];vm.call(self.entry,cycle,phase)
                self.assertEqual((vm.trace_rows,vm.calls),([],[]))

    def test_current_native_maintenance_returns_same_receipt_and_opens_once_between_two_traces(self):
        with mock_patch.object(OwnerVM,'stub',traced_stub):
            old=Integrated(self.before);new=Integrated(self.image)
            self.assertEqual(old.request(),new.request())
            self.assertEqual(old.calls,new.calls)
            self.assertEqual(len([x for x in new.calls if x[0]=='open']),1)
            self.assertEqual([x[:2] for x in new.trace_rows],[(12,0),(12,1)])
            self.assertEqual([x[5] for x in new.trace_rows],[0,2])
            self.assertEqual(old.owners(),new.owners())

    def test_other_roles_and_non_retry_cycles_add_no_trace_or_network_calls(self):
        for role in (0,1,2,4,5):
            with mock_patch.object(OwnerVM,'stub',traced_stub):
                old=Integrated(self.before,role=role);new=Integrated(self.image,role=role)
                self.assertEqual(old.request(),new.request());self.assertEqual(old.calls,new.calls)
                self.assertEqual(new.trace_rows,[])
        for cycle in (1,11,13):
            with mock_patch.object(OwnerVM,'stub',traced_stub):
                old=Integrated(self.before,cycle=cycle);new=Integrated(self.image,cycle=cycle)
                self.assertEqual(old.request(),new.request());self.assertEqual(old.calls,new.calls)
                self.assertEqual(new.trace_rows,[])

if __name__=='__main__':unittest.main(verbosity=2)
