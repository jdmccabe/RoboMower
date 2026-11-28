"""Pinned raw-link SDK execution; no radio, credentials or vendor registration.

Reuses the existing control fixture's mocked transport queue and list lookups.
The raw encoder, protocol registry, data dispatcher and copying routine execute
unchanged. No uploader firmware image is produced or installed.
"""
from pathlib import Path
import struct
import unittest
from test_wifi_native_link import NativeLink,IMAGE,ENTRY,PHY,PAYLOAD,CHANNEL,CALLBACK,frame

OUT=0x2001A000
class RawLink(NativeLink):
    def __init__(self):
        super().__init__();self.source_port=1;self.releases=0
        self.cpu.mem_write(ENTRY+12,struct.pack('<I',1))
    def hook(self,c,a,n,u):
        if a==0x080477EE:
            assert self.packet is not None
            p=self.packet
            c.mem_write(self.reg(0),struct.pack('<I',self.source_port))
            c.mem_write(self.reg(1),struct.pack('<IIB3x',0xFD,int.from_bytes(p[4:8],'little'),p[8]))
            c.mem_write(self.reg(2),struct.pack('<I',len(p[10:-2])))
            c.mem_write(self.reg(3),struct.pack('<I',PAYLOAD))
            c.mem_write(PAYLOAD,p[10:-2]);self.finish();return
        if a==0x08047878:self.releases+=1
        allowed=((0x0803A2A2,0x0803A2F2),(0x0803A5EC,0x0803A66C),
                 (0x0803A6B8,0x0803A734),(0x0803AB50,0x0803AB6C),
                 (0x0803ABAE,0x0803AC44),(0x08035E54,0x08035E7E),
                 (0x080473C8,0x08047424),(0x0803600A,0x08036032),(0x08046770,0x08046774),
                 (0x080201B4,0x08020220),(0x08058332,0x080583CA))
        if any(lo<=a<hi for lo,hi in allowed):return
        return super().hook(c,a,n,u)
    def raw_protocol(self):
        self.run(0x0803A2A2,2,CALLBACK|1)
        self.run(0x0803AA02,CHANNEL,2)
        assert self.cpu.mem_read(ENTRY+16,1)==b'\2'
    def receive_data(self,payload,channel=CHANNEL):
        self.packet=frame(channel,payload,1);self.run(0x0803ABAE,0x200)

class NativeRawLinkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root=Path(__file__).resolve().parent
        current=(root/'../app/private/onboard/native-delivery-image.bin').resolve().read_bytes()
        for lo,hi in ((0x35e54,0x36200),(0x3a2a2,0x3ad30),(0x46200,0x46c10),(0x371f8,0x37280),(0x4815e,0x48524),(0x58928,0x58998),
                      (0x47300,0x47888),(0x58270,0x58900)):
            assert IMAGE[lo:hi]==current[lo:hi],'Current accepted SDK bytes differ from original fixture'
    def test_registering_raw_callback_preserves_existing_rpc_protocol(self):
        vm=RawLink();old=bytes(vm.cpu.mem_read(0x200383B4+0x5AC,8))
        vm.raw_protocol()
        self.assertEqual(bytes(vm.cpu.mem_read(0x200383B4+0x5AC,8)),old)
        self.assertEqual(vm.frames,[])
    def test_native_raw_send_carries_only_http_payload_as_data(self):
        vm=RawLink();vm.raw_protocol();body=b'POST /upload/native-v1 HTTP/1.0\r\n'
        vm.cpu.mem_write(PAYLOAD,body);vm.run(0x0803A5EC,CHANNEL,len(body),PAYLOAD)
        self.assertEqual(vm.frames,[frame(CHANNEL,body,1)])
    def test_raw_route_request_and_ack_are_distinct_from_vendor_registration(self):
        vm=RawLink();vm.run(0x08058332,1,CHANNEL,5)
        self.assertEqual(vm.frames,[frame(CHANNEL,b'\4'+struct.pack('<I',5),0)])
        vm.receive(frame(CHANNEL,b'\5',0))
        self.assertIn((0x00CB000D,CHANNEL),vm.events)
    def test_raw_dispatch_and_read_preserve_payload_and_boundaries(self):
        vm=RawLink();vm.raw_protocol();body=b'HTTP/1.0 200 OK\r\n';vm.receive_data(body)
        self.assertEqual(vm.events,[(0x00CB0000,CHANNEL)])
        vm.cpu.mem_write(OUT,b'\xa5'*256)
        vm.run(0x0803A6B8,CHANNEL,OUT,OUT+4,OUT+16)
        self.assertEqual(vm.word(OUT+4),len(body))
        self.assertEqual(bytes(vm.cpu.mem_read(OUT+16,len(body))),body)
        self.assertEqual(bytes(vm.cpu.mem_read(OUT+16+len(body),8)),b'\xa5'*8)
        self.assertEqual(vm.releases,1)
    def test_unowned_link_or_wrong_physical_port_never_reaches_raw_consumer(self):
        for channel,port in ((CHANNEL+1,1),(CHANNEL,2)):
            with self.subTest(channel=channel,port=port):
                vm=RawLink();vm.raw_protocol();vm.source_port=port;vm.receive_data(b'untrusted',channel)
                self.assertEqual(vm.events,[]);self.assertEqual(vm.releases,1)

if __name__=='__main__':unittest.main(verbosity=2)
