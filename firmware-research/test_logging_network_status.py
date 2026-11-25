"""Execute the fixed status extension and native getters as ARM, without I/O."""
from hashlib import sha256
import os
from pathlib import Path
import struct
import unittest

import prepare_logging_network_status as patch
from test_logging_owner import OwnerVM,OWNER,DEFAULT,CTX
from onboard_logger import inspect_bindings as native
from unicorn import arm_const as arm

BUILD=os.environ.get('OWNER_NETWORK_STATUS_BUILD')
TOKEN,FRAME,INPUT=0x4c474e38,0x20011000,0x20011100


class StatusVM(OwnerVM):
    def __init__(self,image,entry):
        super().__init__(image);self.entry=entry;self.response=None;self.delegated=False
        self.cpu.hook_add(native.UC_HOOK_CODE,self.delegate,begin=patch.OLD_GET&~1,end=patch.OLD_GET&~1)

    def write(self,*args):
        # Unlike the owner fixture, admit no network/backend RAM writes.
        return native.NativeFixture.write(self,*args)

    def hook(self,cpu,address,size,user):
        if address==native.CALLBACK:
            r0,r1,r2,r3=(cpu.reg_read(r) for r in (arm.UC_ARM_REG_R0,arm.UC_ARM_REG_R1,
                                                  arm.UC_ARM_REG_R2,arm.UC_ARM_REG_R3))
            assert r0==FRAME and r1 in (0,1) and r2 in (0,68)
            self.response=(r1,bytes(cpu.mem_read(r3,r2)) if r2 else b'')
            cpu.reg_write(arm.UC_ARM_REG_PC,cpu.reg_read(arm.UC_ARM_REG_LR));return
        super().hook(cpu,address,size,user)

    def delegate(self,cpu,address,size,user):
        assert cpu.reg_read(arm.UC_ARM_REG_R0)==FRAME
        assert cpu.reg_read(arm.UC_ARM_REG_R1)==native.CALLBACK|1
        self.delegated=True
        cpu.reg_write(arm.UC_ARM_REG_PC,cpu.reg_read(arm.UC_ARM_REG_LR))

    def request(self,token=TOKEN,length=64,frame_length=8):
        self.cpu.mem_write(INPUT,struct.pack('<2I',token,length))
        self.cpu.mem_write(FRAME,struct.pack('<I4HI',7,4826,4,0,frame_length,INPUT))
        before=(bytes(self.cpu.mem_read(CTX,0x100)),bytes(self.cpu.mem_read(self.net(1),0xdc)))
        self.call(self.entry,FRAME,native.CALLBACK|1)
        assert before==(bytes(self.cpu.mem_read(CTX,0x100)),bytes(self.cpu.mem_read(self.net(1),0xdc)))
        if self.response and self.response[0]==0:
            values=struct.unpack('<17I',self.response[1]);assert values[:3]==(64,0x314e4d52,1)
            return values[1:]
        return None


@unittest.skipUnless(BUILD,'Set OWNER_NETWORK_STATUS_BUILD to the exact private compiled build')
class StatusTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.before=patch.BASELINE.read_bytes();cls.raw,cls.manifest=patch.artifact(BUILD)
        cls.image=patch.candidate(cls.before,BUILD);cls.entry=cls.manifest['symbols']['rmn_status_get']

    def vm(self):return StatusVM(self.image,self.entry)

    def test_exact_delta_preserves_all_logger_security_network_and_write_code(self):
        allowed=set(range(patch.LOW-native.BASE,patch.LOW-native.BASE+len(self.raw)))
        allowed|=set(range(0x24eb4,0x24eb8))|set(range(0x1fff04,0x1fff10))
        changed={n for n,(a,b) in enumerate(zip(self.before,self.image)) if a!=b}
        self.assertTrue(changed<=allowed)
        self.assertEqual(self.image[0x1e0000:0x1f2000],self.before[0x1e0000:0x1f2000])
        self.assertEqual(self.image[0x24ebc:0x24ec8],self.before[0x24ebc:0x24ec8])
        self.assertEqual(self.manifest['sections'].get('.data',{}).get('bytes',0),0)
        self.assertEqual(self.manifest['sections'].get('.bss',{}).get('bytes',0),0)
        self.assertNotEqual(sha256(self.image).digest(),sha256(self.before).digest())

    def test_idle_snapshot_and_each_independent_blocker_use_native_getters_without_writes(self):
        self.assertEqual(self.vm().request()[14],0)
        for bit in range(10):
            vm=self.vm()
            if bit==0:vm.owners(600)
            elif bit==1:vm.owners(OWNER)
            elif bit==2:vm.set_state(6)
            elif bit==3:vm.net_state(2)
            elif bit==4:
                vm.cpu.mem_write(vm.net(4)+4,b'\1');vm.net_state(2,4)
            elif bit==5:vm.values[0x0803eb66]=4
            elif bit==6:vm.values[0x080872fc]=0
            elif bit==7:vm.values[0x0810420a]=1
            elif bit==8:vm.cpu.mem_write(vm.net(1)+4,b'\0')
            else:vm.cpu.mem_write(vm.net(1)+0xd9,b'\1')
            with self.subTest(bit=bit):
                values=vm.request();self.assertEqual(values[14],1<<bit)
                self.assertEqual(vm.calls,[])

    def test_callback_target_and_tls_are_reported_without_changing_them(self):
        vm=self.vm();self.assertEqual(vm.request()[12:14],(0,0))
        vm=self.vm();vm.cpu.mem_write(vm.net(1)+8,struct.pack('<I',0x081ea891))
        vm.cpu.mem_write(vm.net(1)+0x34,struct.pack('<H',59747))
        vm.cpu.mem_write(vm.net(1)+0x36,b'192.168.50.10\0')
        vm.cpu.mem_write(vm.net(1)+0xdb,b'\1')
        self.assertEqual(vm.request()[12:16],(1,1,0,1))
        vm=self.vm();vm.cpu.mem_write(vm.net(1)+8,struct.pack('<I',0x08111111))
        vm.cpu.mem_write(vm.net(1)+0xd9,b'\1')
        values=vm.request();self.assertEqual((values[9],values[13],values[14]),(1,2,512))

    def test_only_fixed_size_status_is_handled_other_file_reads_are_delegated(self):
        for token in (0,1,0x4c474338,0xffffffff):
            vm=self.vm();vm.request(token);self.assertTrue(vm.delegated);self.assertIsNone(vm.response)
        for width in (0,63,65,0xffffffff):
            vm=self.vm();vm.request(length=width)
            self.assertEqual(vm.response,(1,b''));self.assertFalse(vm.delegated);self.assertEqual(vm.calls,[])
        vm=self.vm();vm.request(frame_length=4);self.assertTrue(vm.delegated)

    def test_missing_owner_provision_refuses_before_native_status_reads(self):
        vm=self.vm();vm.cpu.mem_write(0x081f0400,bytes(12));vm.request()
        self.assertEqual(vm.response,(1,b''));self.assertEqual(vm.calls,[])


if __name__=='__main__':unittest.main()
