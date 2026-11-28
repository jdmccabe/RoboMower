"""Compiled guards plus unchanged native RAW SDK; no mower/radio/owner keys.

Transport queues, endpoint-table lookup and scheduler lock are explicit mocks.
The receive peek/copy/release, protocol registry, selection and send run natively.
"""
from hashlib import sha256
import json
import os
from pathlib import Path
import struct
import unittest
from test_http_native_link import RawLink,OUT
import test_http_native_link as native_link
from test_wifi_native_link import ENTRY,PAYLOAD,CHANNEL,CALLBACK,RETURN
from unicorn.arm_const import UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3
REGISTRY=0x20038960
OTHER=CALLBACK+4
ROOT=Path(__file__).resolve().parent

class GuardedLink(RawLink):
    def __init__(self,build):
        super().__init__();self.depth=0;self.close_calls=[];self.queue_accept=1
        m=json.loads((build/'manifest.json').read_bytes());raw=(build/'delivery.bin').read_bytes()
        assert sha256(raw).hexdigest()==m['sha256']
        for name,digest in m['source_sha256'].items():
            assert sha256((ROOT/'onboard_logger'/name).read_bytes()).hexdigest()==digest,name
        self.symbols=m['symbols'];self.lo=m['flash'];self.hi=self.lo+len(raw);self.cpu.mem_write(self.lo,raw)
    def hook(self,c,a,n,u):
        if self.lo<=a<self.hi:return
        if a==0x0804157A:self.depth+=1;self.finish();return
        if a==0x0804158A:self.depth-=1;self.finish();return
        if a==0x0803A4F0:
            self.close_calls.append(self.reg(0));self.finish();return
        if a==0x08047858 and not self.queue_accept:self.finish(0);return
        return super().hook(c,a,n,u)
    def call(self,name,*args):
        self.run(self.symbols[name],*args);assert self.depth==0
        value=self.cpu.reg_read(UC_ARM_REG_R0)
        return value-2**32 if value>=2**31 else value
    def ready(self):
        assert self.call('rmlr_register',CALLBACK|1)==1
        assert self.call('rmlr_select',CHANNEL,CALLBACK|1)==1
    def slots(self,values):
        self.cpu.mem_write(REGISTRY,b''.join(struct.pack('<B3xI',protocol,cb) for protocol,cb in values))

class GuardedRawSdkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        native_link.NativeRawLinkTests.setUpClass();cls.build=Path(os.environ['RML_RAW_SDK_BUILD']).resolve()
    def vm(self):return GuardedLink(self.build)
    def test_registration_and_local_selection_preserve_rpc_and_send_no_negotiation(self):
        vm=self.vm();rpc=bytes(vm.cpu.mem_read(REGISTRY,8));vm.ready()
        self.assertEqual(vm.frames,[]);self.assertEqual(bytes(vm.cpu.mem_read(REGISTRY,8)),rpc)
        self.assertEqual(vm.call('rmlr_register',CALLBACK|1),1)
    def test_foreign_or_full_registry_is_unchanged_and_refused(self):
        for slots in ([(1,CALLBACK|1),(2,OTHER|1),(0,0)],[(1,CALLBACK|1),(3,OTHER|1),(4,OTHER|1)],
                      [(2,CALLBACK|1),(2,CALLBACK|1),(1,OTHER|1)]):
            with self.subTest(slots=slots):
                vm=self.vm();vm.slots(slots);before=bytes(vm.cpu.mem_read(REGISTRY,24))
                self.assertEqual(vm.call('rmlr_register',CALLBACK|1),0)
                self.assertEqual(bytes(vm.cpu.mem_read(REGISTRY,24)),before)
    def test_unknown_or_foreign_link_has_no_send_close_or_protocol_effect(self):
        for link,cb in ((CHANNEL+1,CALLBACK|1),(CHANNEL,OTHER|1)):
            vm=self.vm();vm.ready();vm.cpu.mem_write(PAYLOAD,b'abc')
            self.assertEqual(vm.call('rmlr_select',link,cb),0)
            self.assertEqual(vm.call('rmlr_send',link,cb,PAYLOAD,3),-1)
            self.assertEqual(vm.call('rmlr_close',link,cb),0)
            self.assertEqual((vm.frames,vm.close_calls),([],[]))
    def test_queue_backpressure_and_send_bounds_are_not_reported_as_bytes_sent(self):
        vm=self.vm();vm.ready();vm.cpu.mem_write(PAYLOAD,b'a'*257)
        for size in (0,257):self.assertEqual(vm.call('rmlr_send',CHANNEL,CALLBACK|1,PAYLOAD,size),-1)
        vm.queue_accept=0;self.assertEqual(vm.call('rmlr_send',CHANNEL,CALLBACK|1,PAYLOAD,256),0)
        self.assertEqual(vm.frames,[])
        vm.queue_accept=1;self.assertEqual(vm.call('rmlr_send',CHANNEL,CALLBACK|1,PAYLOAD,256),256)
        self.assertEqual(len(vm.frames),1)
    def test_receive_uses_real_native_copy_only_after_size_check(self):
        vm=self.vm();vm.ready();raw=b'HTTP/1.0 200 OK'+b'x'*125
        vm.receive_data(raw);vm.cpu.mem_write(OUT,b'\xa5'*800)
        self.assertEqual(vm.call('rmlr_receive',CHANNEL,CALLBACK|1,OUT,256),len(raw))
        self.assertEqual(bytes(vm.cpu.mem_read(OUT,len(raw))),raw)
        self.assertEqual(bytes(vm.cpu.mem_read(OUT+len(raw),16)),b'\xa5'*16)
        self.assertEqual(vm.releases,1)
    def test_oversized_owned_frame_is_dropped_once_without_any_output_write(self):
        vm=self.vm();vm.ready();vm.receive_data(b'x'*769);vm.cpu.mem_write(OUT,b'\xa5'*800)
        self.assertEqual(vm.call('rmlr_receive',CHANNEL,CALLBACK|1,OUT,768),-1)
        self.assertEqual(bytes(vm.cpu.mem_read(OUT,800)),b'\xa5'*800);self.assertEqual(vm.releases,1)
    def test_foreign_physical_frame_is_not_consumed_by_the_wrapper(self):
        vm=self.vm();vm.ready();vm.source_port=2
        # Install a current frame without running the dispatcher, which itself
        # would reject/release it before our callback could ever be invoked.
        from test_wifi_native_link import frame
        vm.packet=frame(CHANNEL,b'foreign',1)
        self.assertEqual(vm.call('rmlr_receive',CHANNEL,CALLBACK|1,OUT,256),-2)
        self.assertEqual(vm.releases,0)
    def test_close_calls_only_owned_native_link(self):
        vm=self.vm();vm.ready();self.assertEqual(vm.call('rmlr_close',CHANNEL,CALLBACK|1),1)
        self.assertEqual(vm.close_calls,[CHANNEL])

if __name__=='__main__':unittest.main(verbosity=2)
