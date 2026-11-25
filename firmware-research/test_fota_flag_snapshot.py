"""Exact native access matrix and original cache reader, with synthetic RAM."""
import struct
import unittest

import prepare_fota_flag_snapshot as patch
from test_collector_diagnostics import PolicyVM,BASE,INPUT
from test_collector_settings_snapshot import NativeReader
import test_collector_channel_settings as settings


class Access(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.image=patch.build(BASE)

    def test_only_four_exact_service_reads_are_added(self):
        vm=PolicyVM(self.image)
        for group in (0,0x257,0x258,0x259,0xffffffff):
            for offset in range(18):
                for width in (0,1,2,4,16,40):
                    data=struct.pack('<III',group,offset,width)
                    self.assertEqual(vm.run(patch.OPERATION,payload=data),0 if data in patch.READ_ARGUMENTS else 5)

    def test_roles_length_pointer_and_writes_remain_refused(self):
        vm=PolicyVM(self.image);data=struct.pack('<III',patch.GROUP,12,1)
        for level in (0,1,4,5):self.assertEqual(vm.run(patch.OPERATION,level=level,payload=data),5)
        for length,pointer in ((0,INPUT),(11,INPUT),(13,INPUT),(12,0)):
            self.assertEqual(vm.run(patch.OPERATION,payload=data,declared=length,input_pointer=pointer),5)
        for minor in (0,1,3,4,5):self.assertEqual(vm.run((4804,minor),payload=data),5)
        self.assertEqual(vm.run((5296,8)),5)

    def test_entire_original_table_and_six_roles_preserved_outside_fixed_reads(self):
        old,new=PolicyVM(BASE),PolicyVM(self.image)
        start=patch.original.ACCESS_TABLE-patch.original.FLASH
        table=BASE[start:start+patch.original.ACCESS_COUNT*8]
        for major,minor,_ in struct.iter_unpack('<HHI',table):
            for role in range(6):self.assertEqual(new.run((major,minor),level=role),old.run((major,minor),level=role))

    def test_sector_fences_footer_and_existing_native_settings_handler_preserved(self):
        patch.original.check_footer(self.image)
        self.assertEqual(self.image[0x1a3f6c:0x1a4000],BASE[0x1a3f6c:0x1a4000])
        changed=[n for n,(a,b) in enumerate(zip(BASE,self.image)) if a!=b]
        self.assertTrue(all(0x20000<=n<0x40000 or 0x1e0000<=n<0x200000 for n in changed))


class FotaReader(NativeReader):
    def __init__(self):
        super().__init__(BASE,settings.SettingsFixture(BASE).settings)
        table=[struct.unpack_from('<II',BASE,settings.SETTINGS_TABLE-settings.native.BASE+i*8) for i in range(96)]
        index=table.index((patch.GROUP,16));self.group=settings.CACHE+sum(size for _,size in table[:index])
        self.cpu.mem_write(self.group,bytes([1,1])+bytes(14))

    def request(self,offset):
        self.done,self.reply,self.chunk=False,None,(offset,1)
        self.cpu.mem_write(settings.FRAME,struct.pack('<IHHHHI',1,*patch.OPERATION,0,12,settings.PAYLOAD))
        self.cpu.mem_write(settings.PAYLOAD,struct.pack('<III',patch.GROUP,offset,1))
        self.call(0x081a3f6c,settings.FRAME,settings.native.CALLBACK|1)
        assert not self.locked and self.reply is not None
        return self.reply


class Reader(unittest.TestCase):
    def test_all_four_reads_preserve_cache_and_return_padded_single_byte(self):
        vm=FotaReader();before=vm.cache_snapshot()
        for offset in patch.OFFSETS:self.assertEqual(vm.request(offset),(0,bytes([int(offset<2)])+bytes(39)))
        self.assertEqual(vm.cache_snapshot(),before);self.assertEqual(vm.notifications,0)

    def test_uninitialized_parameter_is_an_error_not_a_synthetic_false(self):
        vm=FotaReader();pos=vm.group-settings.CACHE+12
        vm.cpu.mem_write(settings.VALIDITY+pos//8,bytes([0xff^(1<<(pos%8))]))
        before=vm.cache_snapshot();self.assertEqual(vm.request(12),(1,b''))
        self.assertEqual(vm.cache_snapshot(),before);self.assertEqual(vm.notifications,0)


if __name__=='__main__':unittest.main(verbosity=2)
