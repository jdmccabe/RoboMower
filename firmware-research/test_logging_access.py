"""Execute the read-only logging access guard against exact C1 policy bytes."""
import struct
import unittest

import prepare_logging_access as h
from test_collector_diagnostics import PolicyVM, BASE
import test_native_autofota_guard as c1_checks


class LoggingAccess(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c1=h.c1.build(BASE)
        cls.image=h.build(cls.c1)

    def test_only_exact_read_shapes_gain_service_access(self):
        vm=PolicyVM(self.image)
        for op,(shape,name) in h.READS.items():
            valid={'empty':[b''],'channel':[struct.pack('<I',8)],
                   'backend':[bytes([n]) for n in range(5)],
                   'socket':[struct.pack('<I',n) for n in range(8)],
                   'settings':list(h.settings.READ_ARGUMENTS)}[shape]
            for raw in valid:self.assertEqual(vm.run(op,payload=raw),0,(name,raw))
            for raw in (b'x',bytes(2),bytes(3),bytes(5),bytes(13)):
                if raw not in valid:self.assertEqual(vm.run(op,payload=raw),5,(name,raw))

    def test_other_roles_indices_nulls_and_stale_settings_are_denied(self):
        before,after=PolicyVM(self.c1),PolicyVM(self.image)
        for op,(shape,_) in h.READS.items():
            raw={'empty':b'','channel':struct.pack('<I',8),'backend':b'\0','socket':bytes(4),'settings':next(iter(h.settings.READ_ARGUMENTS))}[shape]
            for level in (0,1,3,4,5):self.assertEqual(after.run(op,level=level,payload=raw),before.run(op,level=level,payload=raw))
            if raw:self.assertEqual(after.run(op,payload=raw,input_pointer=0),5)
        for n in (0,7,9,10,0xffffffff):self.assertEqual(after.run((5412,7),payload=struct.pack('<I',n)),5)
        for n in (5,255):self.assertEqual(after.run((5090,4),payload=bytes([n])),5)
        for raw in (struct.pack('<III',0x291,0,40),struct.pack('<III',0x292,4,41),struct.pack('<III',0x292,5,40)):
            self.assertEqual(after.run((4804,2),payload=raw),5)

    def test_setters_and_acquisition_commands_keep_original_permissions(self):
        before,after=PolicyVM(self.c1),PolicyVM(self.image)
        for op in ((4804,3),(5412,8),(5412,9),(5412,10),(5412,17),(5612,1),(5612,2),(5090,0),(5090,1),(5090,3),(5090,20),(5092,1),(5092,9),(4586,0)):
            for level in range(6):self.assertEqual(after.run(op,level=level,payload=bytes(12)),before.run(op,level=level,payload=bytes(12)),(op,level))

    def test_existing_c1_connection_guard_is_unchanged(self):
        self.assertEqual(c1_checks.fixture.GuardVM(self.c1).run(),0)
        self.assertEqual(c1_checks.fixture.GuardVM(self.image).run(),0)

    def test_footer_scope_and_wrong_preimage(self):
        h.native.check_footer(self.image)
        changes=[i for i,(a,b) in enumerate(zip(self.c1,self.image)) if a!=b]
        self.assertTrue(all(0x20000<=i<0x40000 or 0x1e0000<=i<0x200000 for i in changes))
        with self.assertRaises(ValueError):h.build(BASE)


if __name__=='__main__':unittest.main(verbosity=2)
