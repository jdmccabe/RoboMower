"""Execute native root construction and raw-open completion offline.

The native constructor, initialisation, serializer and ACK handler are unchanged.
List allocation/lookups and transport queues are explicit fixture boundaries.
No radio, PIN, vendor registration or writable firmware is involved.
"""
import struct
import unittest
from test_http_native_link import RawLink, ENTRY, CHANNEL, CALLBACK, OUT, frame
from test_wifi_native_link import STACK, IMAGE
from unicorn.arm_const import UC_ARM_REG_R0

class RootLink(RawLink):
    def __init__(self):
        super().__init__()
        self.allocations=[]
        self.cpu.mem_write(OUT,b'WifiBle\0')
    def hook(self,c,a,n,u):
        if a==0x08035EE8:
            assert self.reg(0)==0x200383B8 and self.reg(1)==CHANNEL
            self.allocations.append(self.reg(1));self.finish(ENTRY);return
        if a==0x08047760:
            assert self.reg(0)==CHANNEL
            self.finish();return  # Reset the mocked physical-association table.
        if a==0x08046968:
            self.finish(2048);return  # Physical maximum packet size.
        if a==0x080588E8:
            assert self.reg(0)==0xffffffff
            payload=bytes(c.mem_read(self.reg(2),self.reg(1)))
            self.frames.append(frame(0,payload,0));self.finish();return
        if a==0x08047372:
            assert self.reg(0)==CHANNEL and self.reg(1)==1
            self.finish(0);return  # No relay association in this endpoint fixture.
        allowed=((0x0803A3E8,0x0803A49E),(0x0803AC48,0x0803AC62),
                 (0x0804620E,0x08046254),(0x08058462,0x080584AE),
                 (0x080423DC,0x08042480),(0x0803FD60,0x0803FD9A),
                 (0x080310F4,0x08031152),
                 (0x080466E6,0x08046724),(0x0803AAB2,0x0803AB00))
        if any(lo<=a<hi for lo,hi in allowed):return
        return super().hook(c,a,n,u)
    def construct(self,raw):
        self.cpu.mem_write(STACK,struct.pack('<I',2))
        self.run(0x0803A43E if raw else 0x0803A3E8,51,OUT,CALLBACK|1,CHANNEL)
        assert self.cpu.reg_read(UC_ARM_REG_R0)==1

class NativeRootTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from pathlib import Path
        baseline=(Path(__file__).resolve().parent/'../app/private/onboard/native-delivery-image.bin').resolve().read_bytes()
        for lo,hi in ((0x3a3e8,0x3a4ae),(0x3aab2,0x3ab50),(0x3ac48,0x3ac62),
                      (0x4620e,0x46254),(0x466e6,0x46724),(0x58462,0x584ae)):
            assert baseline[lo:hi]==IMAGE[lo:hi], 'Native contract bytes changed'
    def test_ordinary_constructor_sends_ordinary_open_and_protocol_zero(self):
        vm=RootLink();vm.construct(False)
        expected=b'\x14'+struct.pack('<II',CHANNEL,51)+b'WifiBle\0'
        self.assertEqual(vm.frames,[frame(0,expected,0)])
        self.assertEqual(vm.cpu.mem_read(ENTRY+16,1),b'\0')
        self.assertEqual(vm.word(ENTRY+24),CALLBACK|1)
        self.assertEqual(vm.word(ENTRY+12),0xffffffff)
    def test_raw_constructor_retains_requested_protocol_and_sends_raw_open(self):
        vm=RootLink();vm.construct(True)
        expected=b'\x1a'+struct.pack('<II',CHANNEL,51)+b'WifiBle\0'
        self.assertEqual(vm.frames,[frame(0,expected,0)])
        self.assertEqual(vm.cpu.mem_read(ENTRY+16,1),b'\2')
        self.assertEqual(vm.word(ENTRY+24),CALLBACK|1)
        self.assertEqual(vm.word(ENTRY+12),0xffffffff)
    def test_native_raw_success_completion_associates_and_calls_owner(self):
        vm=RootLink();vm.construct(True);vm.frames.clear()
        vm.receive(frame(0,b'\x1b\1'+struct.pack('<I',CHANNEL),0))
        self.assertEqual(vm.events,[(0x00cb0009,CHANNEL)])
        self.assertEqual(vm.associations,[(CHANNEL,1)])
        self.assertEqual(vm.word(ENTRY+12),1)
        self.assertEqual(vm.cpu.mem_read(ENTRY+16,1),b'\2')
        self.assertEqual(vm.frames,[frame(0,b'\x1c'+struct.pack('<I',CHANNEL),0)])
    def test_unknown_raw_completion_does_not_associate(self):
        vm=RootLink();vm.construct(True);vm.frames.clear()
        vm.receive(frame(0,b'\x1b\1'+struct.pack('<I',CHANNEL+1),0))
        self.assertEqual(vm.events,[])
        self.assertEqual(vm.associations,[])
        self.assertEqual(vm.word(ENTRY+12),0xffffffff)
        self.assertEqual(vm.frames,[])
    def test_native_raw_rejection_does_not_associate(self):
        vm=RootLink();vm.construct(True);vm.frames.clear()
        vm.receive(frame(0,b'\x1b\0'+struct.pack('<I',CHANNEL),0))
        self.assertEqual(vm.events,[(0x00cb000a,CHANNEL)])
        self.assertEqual(vm.associations,[])
        self.assertEqual(vm.word(ENTRY+12),0xffffffff)
        self.assertEqual(vm.frames,[])

if __name__=='__main__':unittest.main(verbosity=2)
