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
from test_wifi_native_link import ENTRY,PAYLOAD,CHANNEL,CALLBACK,RETURN,STACK,frame
from unicorn.arm_const import UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3
REGISTRY=0x20038960
OTHER=CALLBACK+4
ROOT=Path(__file__).resolve().parent

class GuardedLink(RawLink):
    def __init__(self,build):
        super().__init__();self.depth=0;self.close_calls=[];self.queue_accept=1
        self.mutex_available=1;self.encode_ok=1;self.encode_bytes=None;self.reserve_override=None;self.transmit_calls=[]
        self.cpu.mem_write(0x2002B190,struct.pack('<I',0x1234))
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
        if a==0x0803722E:
            self.transmit_calls.append(('mutex_take',self.reg(0),self.reg(1)))
            assert self.reg(0)==0x1234
            self.finish(self.mutex_available);return
        if a==0x080371F8:
            self.transmit_calls.append(('mutex_release',self.reg(0)))
            self.finish();return
        if a==0x08046B10:
            # The actual stock queue front and compiled zero-wait front call
            # this same encoder with the same six arguments. Physical driver
            # callbacks and queue copying remain explicit fixture boundaries.
            from unicorn.arm_const import UC_ARM_REG_SP
            pointer,out=struct.unpack('<2I',bytes(c.mem_read(c.reg_read(UC_ARM_REG_SP),8)))
            assert (self.reg(0),self.reg(1),self.reg(2))==(0xFD,CHANNEL,1)
            self.pending=bytes(c.mem_read(pointer,self.reg(3)))
            length=len(self.pending)+12 if self.encode_bytes is None else self.encode_bytes
            c.mem_write(out,struct.pack('<I',length));self.pending_encoded=length
            self.transmit_calls.append(('encode',self.reg(3),self.pending));self.finish(self.encode_ok);return
        if a==0x0804815E:
            assert self.reg(0)==1 and self.reg(2)==0x2002A990
            self.transmit_calls.append(('reserve',self.reg(1)))
            self.finish(self.reserve_override if self.reserve_override is not None else self.pending_encoded if self.queue_accept else 0);return
        if a==0x08058930:
            h=struct.unpack('<IIB3x',bytes(c.mem_read(self.reg(1),12)))
            assert h==(0xFD,CHANNEL,1) and self.reg(0)==1
            data=bytes(c.mem_read(self.reg(2),self.reg(3)));assert data==self.pending
            self.frames.append(frame(CHANNEL,data,1));self.transmit_calls.append(('serialize',len(data)))
            self.finish();return
        if 0x08046982<=a<0x080469EA:return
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
    def test_zero_wait_front_matches_stock_size_reserve_serialize_and_release(self):
        raw=b'POST /upload/native-v1 HTTP/1.0\r\n'
        vm=self.vm();vm.ready();vm.cpu.mem_write(PAYLOAD,raw)
        self.assertEqual(vm.call('rmlr_send',CHANNEL,CALLBACK|1,PAYLOAD,len(raw)),len(raw))
        actual=vm.transmit_calls;stock=self.vm();stock.cpu.mem_write(PAYLOAD,raw)
        stock.cpu.mem_write(STACK,struct.pack('<2I',len(raw),PAYLOAD))
        stock.run(0x08046982,1,0xFD,CHANNEL,1)
        self.assertEqual(stock.cpu.reg_read(UC_ARM_REG_R0),1)
        self.assertEqual(actual[0],('mutex_take',0x1234,0))
        self.assertEqual(stock.transmit_calls[0],('mutex_take',0x1234,0xffffffff))
        self.assertEqual(actual[1:],stock.transmit_calls[1:]);self.assertEqual(vm.frames,stock.frames)
    def test_busy_mutex_returns_before_encoder_reservation_or_release(self):
        vm=self.vm();vm.ready();vm.mutex_available=0
        vm.cpu.mem_write(PAYLOAD,b'abc')
        self.assertEqual(vm.call('rmlr_send',CHANNEL,CALLBACK|1,PAYLOAD,3),0)
        self.assertEqual(vm.transmit_calls,[('mutex_take',0x1234,0)])
        self.assertEqual(vm.frames,[])
    def test_partial_reservation_fails_stream_instead_of_reporting_retryable_zero(self):
        for reserved in (1,1025):
            vm=self.vm();vm.ready();vm.reserve_override=reserved;vm.cpu.mem_write(PAYLOAD,b'abc')
            self.assertEqual(vm.call('rmlr_send',CHANNEL,CALLBACK|1,PAYLOAD,3),-1)
            self.assertEqual(vm.transmit_calls[-1],('mutex_release',0x1234))
            self.assertEqual(vm.frames,[])
    def test_encoder_refusal_and_invalid_size_release_mutex_without_reserving(self):
        for okay,count in ((0,None),(1,0),(1,1025)):
            vm=self.vm();vm.ready();vm.encode_ok=okay;vm.encode_bytes=count
            vm.cpu.mem_write(PAYLOAD,b'abc')
            self.assertEqual(vm.call('rmlr_send',CHANNEL,CALLBACK|1,PAYLOAD,3),-1)
            self.assertEqual(vm.transmit_calls[-1],('mutex_release',0x1234))
            self.assertFalse(any(call[0] in ('reserve','serialize') for call in vm.transmit_calls))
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
