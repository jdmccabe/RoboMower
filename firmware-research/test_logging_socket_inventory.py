"""Exact-image read-only socket inventory checks; synthetic RAM, no hardware."""
import os
from pathlib import Path
import struct
import unittest
from unittest.mock import patch

import prepare_logging_socket_inventory as inventory
from decode_logging_socket_inventory import decode
from test_logging_owner import OwnerVM,NET,LOG,CTX,OWNER,DEFAULT
from test_logging_retry_probe import Integrated,string
from onboard_logger import inspect_bindings as native
from unicorn import arm_const as arm

ORDER={0:0,1:1,2:2,6:3,3:4,4:5,5:6,7:7}
BACKENDS=(0,1,2,0,1,2,3,3)
OLD_STUB=OwnerVM.stub

def capture(self,cpu,address,size,user):
    if address==LOG and string(cpu,cpu.reg_read(arm.UC_ARM_REG_R1))=='RoboMowerSlots.c':
        assert cpu.reg_read(arm.UC_ARM_REG_R0)==0 and cpu.reg_read(arm.UC_ARM_REG_R2)==1
        assert string(cpu,cpu.reg_read(arm.UC_ARM_REG_R3))=='^%u^%u^%u^%u^%u^%u^%u'
        self.trace_rows.append(struct.unpack('<7I',bytes(cpu.mem_read(cpu.reg_read(arm.UC_ARM_REG_SP),28))))
        cpu.reg_write(arm.UC_ARM_REG_PC,cpu.reg_read(arm.UC_ARM_REG_LR));return
    OLD_STUB(self,cpu,address,size,user)

class ReadOnly(OwnerVM):
    net=staticmethod(lambda slot:NET+8+ORDER[slot]*0xdc)
    def write(self,*args):return native.NativeFixture.write(self,*args)

class AllSlots(Integrated):
    net=staticmethod(ReadOnly.net)

def fill(vm):
    for bid in range(4):
        base=0xc0000004+bid*0x18c
        vm.cpu.mem_write(base+12,bytes([bid+1]))
        vm.cpu.mem_write(base+24,struct.pack('<3I',*([OWNER]+[7]*bid+[0]*(2-bid) if bid<3 else [7]*3)))
    for slot in range(8):
        base=ReadOnly.net(slot)
        vm.cpu.mem_write(base,struct.pack('<IBBH',slot,slot%2,0,slot+20)+struct.pack('<I',DEFAULT))
        vm.cpu.mem_write(base+0xb8,struct.pack('<I',slot%4))
        vm.cpu.mem_write(base+0xd9,bytes([1,slot%2,1]))
        vm.cpu.mem_write(base+0x9e,bytes([slot%2]))

class InventoryChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder=Path(os.environ['OWNER_SOCKET_INVENTORY_BUILD'])
        _,cls.build=inventory.artifact(cls.folder)
        cls.before=inventory.BASELINE.read_bytes()
        cls.image=inventory.candidate(cls.before,cls.folder)
        cls.entry=cls.build['symbols']['rmn_retry_trace']

    def test_all_slots_are_independent_non_mutating_snapshots(self):
        with patch.object(OwnerVM,'stub',capture):
            vm=ReadOnly(self.image);fill(vm);vm.trace_rows=[]
            before=(bytes(vm.cpu.mem_read(0xc0000000,0x1000)),bytes(vm.cpu.mem_read(NET,0x1000)))
            vm.call(self.entry,12,0)
            self.assertEqual(len(vm.trace_rows),8)
            for slot,row in enumerate(vm.trace_rows):
                bid=BACKENDS[slot]
                own,foreign=(1,bid) if bid<3 else (0,3)
                reported=slot%4 if slot%2 else 0
                decoded=decode('fixture/1/I/RoboMowerSlots.c/1/'+''.join('^'+str(v) for v in row))
                expected=dict(cycle=12,socket=slot,phase='before_retry',backend=bid,
                    state_reported=reported,state_raw=slot%4,available=slot%2,
                    tls_reported=1,tls_requested=slot%2,certificate_validation=slot%2,
                    backend_state=bid+1,power=1,network_ready=1,external_available=1,
                    logger_leases=own,foreign_leases=foreign,callback_kind=1,
                    pc_target_matches=0,port_id=slot+20,atomic_snapshot=False,
                    independently_usable_for_logging=None)
                self.assertEqual({key:decoded[key] for key in expected},expected)
            self.assertEqual(before,(bytes(vm.cpu.mem_read(0xc0000000,0x1000)),bytes(vm.cpu.mem_read(NET,0x1000))))
            self.assertEqual(vm.calls,[])

    def test_cadence_phase_and_invalid_calls(self):
        with patch.object(OwnerVM,'stub',capture):
            for cycle in (12,24,60,120,240):
                vm=ReadOnly(self.image);vm.trace_rows=[];vm.call(self.entry,cycle,1)
                self.assertEqual([r[1] for r in vm.trace_rows],list(range(256,264)))
            for cycle,phase in ((0,0),(1,0),(36,1),(119,0),(12,2),(12,0xffffffff)):
                vm=ReadOnly(self.image);vm.trace_rows=[];vm.call(self.entry,cycle,phase)
                self.assertEqual(vm.trace_rows,[])

    def test_maintenance_receipt_and_existing_connection_calls_are_unchanged(self):
        with patch.object(OwnerVM,'stub',capture):
            for tls in (0,1):
                old,new=AllSlots(self.before),AllSlots(self.image)
                for vm in (old,new):vm.cpu.mem_write(vm.net(1)+0xd9,bytes([tls]))
                self.assertEqual(old.request(),new.request())
                self.assertEqual(old.calls,new.calls)
                self.assertEqual(len(new.trace_rows),16)

    def test_no_trace_outside_native_advanced_maintenance_role(self):
        with patch.object(OwnerVM,'stub',capture):
            old,new=AllSlots(self.before,role=0),AllSlots(self.image,role=0)
            self.assertEqual(old.request(),new.request());self.assertEqual(old.calls,new.calls)
            self.assertFalse(new.trace_rows)

    def test_image_delta_has_no_owner_rpc_security_or_motion_changes(self):
        changed={n for n,(a,b) in enumerate(zip(self.before,self.image)) if a!=b}
        allowed=set(range(inventory.SHIM-native.BASE,inventory.SHIM_END-native.BASE))|set(range(inventory.LOW-native.BASE,inventory.HIGH-native.BASE))|set(range(0x1fff04,0x1fff10))
        self.assertTrue(changed<=allowed)
        self.assertEqual(self.before[0x1ea800:0x1ec000],self.image[0x1ea800:0x1ec000])
        self.assertFalse(self.build['sections'].get('.data',{}).get('bytes',0))
        self.assertFalse(self.build['sections'].get('.bss',{}).get('bytes',0))

if __name__=='__main__':unittest.main(verbosity=2)
