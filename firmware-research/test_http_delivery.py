"""Run the real standalone ARM uploader against synthetic files and PC inboxes.

Native RTOS/radio binding is absent. The real C file/HMAC/HTTP/ACK state machines
run in Cortex-M4 emulation. One test uses the actual PC HTTP server on loopback.
"""
import errno
from hashlib import sha256
import json
import os
from pathlib import Path
import select
import socket
import struct
import sys
import tempfile
import threading
import time
import unittest

ROOT=Path(__file__).resolve().parent
sys.path[:0]=[str(ROOT.parent),str(ROOT/'tools/firmware-analysis-deps')]
from unicorn import Uc,UC_ARCH_ARM,UC_MODE_THUMB,UC_MODE_MCLASS,UC_HOOK_CODE,UC_HOOK_MEM_WRITE,UC_PROT_READ,UC_PROT_EXEC,UC_QUERY_TIMEOUT
from unicorn.arm_const import (UC_CPU_ARM_CORTEX_M4,UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,
 UC_ARM_REG_R3,UC_ARM_REG_SP,UC_ARM_REG_LR,UC_ARM_REG_PC)
from app.server.collector_store import CollectorStore,CollectorProfile
from app.server.onboard_receiver import server
from app.server.onboard_store import OnboardStore,DeviceProfile
from app.server.test_collector_delivery import DEVICE,KEY,SERIAL,MID,native_file

RAM,DELIVERY,ENGINE=0x20010000,0xC0200000,0xC0210000
STACK,RETURN=0x2004F000,0x081FF000
CB={name:0x081FF100+i*8 for i,name in enumerate(('select','source_read','source_close','open','connected','write','read','close'))}
REGS=(UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3)

class Wire:
    def __init__(self,store,profiles):
        self.store,self.profiles=store,profiles
        self.opens=self.closes=0;self.request=bytearray();self.response=bytearray()
        self.packets=[];self.accepted=[];self.headers=[];self.last_ack=None
        self.send_width=17;self.read_width=13;self.open_failures=0;self.unavailable=False
        self.drop_acks=0;self.bad_acks=0;self.stale_acks=0;self.header_override=None
        self.stall_reply=False;self.write_blocked=False;self.broken=False
    def open(self):
        self.opens+=1
        if self.unavailable:return -1
        if self.open_failures:self.open_failures-=1;return -1
        self.request.clear();self.response.clear();self.broken=False;return 1
    def connected(self):return 1
    def write(self,raw):
        if self.write_blocked:return 0
        n=min(len(raw),self.send_width);self.request.extend(raw[:n])
        if b'\r\n\r\n' in self.request:
            head,body=bytes(self.request).split(b'\r\n\r\n',1)
            size=int(next(line.split(b':',1)[1] for line in head.split(b'\r\n') if line.startswith(b'Content-Length:')))
            if len(body)==size:
                assert head.startswith(b'POST /upload/native-v1 HTTP/1.0\r\n')
                self.headers.append(head);self.packets.append(body)
                ack,imported=self.store.accept(body,self.profiles);self.accepted.append(imported)
                if self.drop_acks:self.drop_acks-=1;self.broken=True;return n
                response_ack=ack
                if self.bad_acks:self.bad_acks-=1;response_ack=ack[:-1]+bytes([ack[-1]^1])
                elif self.stale_acks and self.last_ack is not None:self.stale_acks-=1;response_ack=self.last_ack
                self.last_ack=ack
                header=self.header_override or (b'HTTP/1.0 200 OK\r\nContent-Type: application/vnd.robomower.collector-v1\r\nContent-Length: 140\r\nConnection: close\r\n\r\n')
                self.response.extend(header+response_ack)
            else:assert len(body)<size
        return n
    def read(self,count):
        if self.broken:return -1
        if self.stall_reply:return b''
        n=min(count,self.read_width,len(self.response));raw=bytes(self.response[:n]);del self.response[:n];return raw
    def close(self):self.closes+=1

class SocketWire:
    def __init__(self,port):
        self.port=port;self.socket=None;self.opens=self.closes=0
    def open(self):
        self.opens+=1;self.socket=socket.socket();self.socket.setblocking(False)
        code=self.socket.connect_ex(('127.0.0.1',self.port))
        if code not in (0,errno.EINPROGRESS,errno.EWOULDBLOCK,10035):self.socket.close();self.socket=None;return -1
        return 1
    def connected(self):
        if not select.select([], [self.socket], [],0)[1]:return 0
        return -1 if self.socket.getsockopt(socket.SOL_SOCKET,socket.SO_ERROR) else 1
    def write(self,raw):
        try:return self.socket.send(raw)
        except BlockingIOError:return 0
        except OSError:return -1
    def read(self,count):
        try:
            raw=self.socket.recv(count);return raw if raw else -1
        except BlockingIOError:return b''
        except OSError:return -1
    def close(self):
        self.closes+=1
        if self.socket:self.socket.close();self.socket=None

class ArmClient:
    def __init__(self,build,files,wire):
        self.files,self.wire=files,wire;self.now=0;self.highwater=STACK;self.source_reads=0
        manifest=json.loads((build/'manifest.json').read_text(encoding='utf-8'))
        for name,digest in manifest['source_sha256'].items():
            assert sha256((ROOT/'onboard_logger'/name).read_bytes()).hexdigest()==digest,name
        raw=(build/'delivery.bin').read_bytes();assert sha256(raw).hexdigest()==manifest['sha256']
        self.symbols=manifest['symbols'];self.cpu=c=Uc(UC_ARCH_ARM,UC_MODE_THUMB|UC_MODE_MCLASS)
        c.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_M4);c.mem_map(0x08000000,0x200000)
        c.mem_write(manifest['flash'],raw);c.mem_protect(0x08000000,0x200000,UC_PROT_READ|UC_PROT_EXEC)
        c.mem_map(0x20000000,0x50000);c.mem_map(DELIVERY,0x40000)
        c.hook_add(UC_HOOK_CODE,self.hook,begin=RETURN,end=max(CB.values())+4);c.hook_add(UC_HOOK_MEM_WRITE,self.check_write)
        c.mem_write(RAM+0x100,DEVICE);c.mem_write(RAM+0x120,KEY)
        c.mem_write(RAM,struct.pack('<3I',RAM+0x100,RAM+0x120,SERIAL))
        c.mem_write(RAM+0x20,struct.pack('<4I',CB['select']|1,CB['source_read']|1,CB['source_close']|1,123))
        c.mem_write(RAM+0x40,struct.pack('<7I',123,*[CB[n]|1 for n in ('open','connected','write','read','close')],0)[:24])
        # rmlh_io is context followed by five callback pointers (six words).
        assert self.call('rmld_init',DELIVERY,RAM,RAM+0x20)==1
        assert self.call('rmlh_init',ENGINE,DELIVERY,RAM+0x40)==1
        assert self.call('rmld_context_bytes')<ENGINE-DELIVERY
        assert self.call('rmlh_context_bytes')<0x10000
    def check_write(self,c,access,a,n,v,u):
        assert (DELIVERY<=a and a+n<=DELIVERY+0x40000) or (RAM<=a and a+n<=RAM+0x1000) or (STACK-4096<=a and a+n<=STACK),hex(a)
        if STACK-4096<=a<STACK:self.highwater=min(self.highwater,a)
    def hook(self,c,a,n,u):
        if a==RETURN:self.done=True;c.emu_stop();return
        if a not in CB.values():return
        name=next(k for k,v in CB.items() if v==a);args=[c.reg_read(r) for r in REGS];result=1
        if name=='select':
            cursor=args[1];candidates=[k for k in sorted(self.files) if cursor==0xffffffff or k>cursor]
            if candidates:
                number=candidates[0];c.mem_write(args[2],struct.pack('<I',number));c.mem_write(args[3],struct.pack('<I',len(self.files[number])))
            else:result=0
        elif name=='source_read':
            sp=c.reg_read(UC_ARM_REG_SP);count,copied=struct.unpack('<2I',bytes(c.mem_read(sp,8)))
            raw=self.files[args[1]][args[2]:args[2]+count];assert len(raw)==count
            c.mem_write(args[3],raw);c.mem_write(copied,struct.pack('<I',count));self.source_reads+=1
        elif name=='source_close':pass
        elif name=='open':result=self.wire.open()
        elif name=='connected':result=self.wire.connected()
        elif name=='write':result=self.wire.write(bytes(c.mem_read(args[1],args[2])))
        elif name=='read':
            raw=self.wire.read(args[2])
            if isinstance(raw,int):result=raw
            else:
                if raw:c.mem_write(args[1],raw)
                result=len(raw)
        elif name=='close':self.wire.close()
        c.reg_write(UC_ARM_REG_R0,result&0xffffffff);c.reg_write(UC_ARM_REG_PC,c.reg_read(UC_ARM_REG_LR))
    def call(self,name,*args):
        c=self.cpu;self.done=False
        for reg,value in zip(REGS,(*args,0,0,0,0)):c.reg_write(reg,value)
        c.reg_write(UC_ARM_REG_SP,STACK);c.reg_write(UC_ARM_REG_LR,RETURN|1)
        c.emu_start(self.symbols[name]|1,RETURN+4,count=30000000,timeout=15000000)
        assert self.done and c.reg_read(UC_ARM_REG_SP)==STACK,(name,hex(c.reg_read(UC_ARM_REG_PC)),c.query(UC_QUERY_TIMEOUT))
        return c.reg_read(UC_ARM_REG_R0)
    def step(self,delta=10):
        self.now=(self.now+delta)&0xffffffff;return self.call('rmlh_step',ENGINE,self.now)
    def status(self):
        self.call('rmlh_status',ENGINE,RAM+0x200);return struct.unpack('<6I',bytes(self.cpu.mem_read(RAM+0x200,24)))
    def source_status(self):
        self.call('rmld_status',DELIVERY,RAM+0x200);return struct.unpack('<8I',bytes(self.cpu.mem_read(RAM+0x200,32)))
    def until(self,predicate,limit=3000,delta=10,real=False):
        for _ in range(limit):
            self.step(delta)
            if predicate():return
            if real:time.sleep(.001)
        raise AssertionError(('bounded client did not reach expected behavior',self.status(),self.source_status()))

class HttpClientTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.build=Path(os.environ['RML_HTTP_BUILD']).resolve()
    def setUp(self):
        parent=ROOT.parent/'app/private/test-workspaces';parent.mkdir(parents=True,exist_ok=True)
        temp=tempfile.TemporaryDirectory(dir=parent);self.addCleanup(temp.cleanup);self.root=Path(temp.name)
        self.store=CollectorStore(self.root/'native.sqlite3')
        self.profiles={DEVICE:CollectorProfile(MID,SERIAL,KEY)}
    def client(self,files=None):
        wire=Wire(self.store,self.profiles);client=ArmClient(self.build,files or {10:native_file()},wire);return client,wire
    def test_fragmented_http_uploads_multiple_files_and_never_opens_when_empty(self):
        client,wire=self.client({10:native_file(),11:native_file(range(12,24))})
        client.until(lambda:client.status()[1]==2)
        self.assertEqual((wire.opens,wire.closes),(2,2));self.assertEqual(len(self.store.saved_logs(MID,SERIAL)['files']),2)
        for _ in range(40):client.step(5000)
        self.assertEqual(wire.opens,2);self.assertLess(STACK-client.highwater,4096)
    def test_lost_ack_resends_exact_packet_after_durable_commit_without_duplicate_samples(self):
        client,wire=self.client();wire.drop_acks=1
        client.until(lambda:client.status()[1]==1,delta=100)
        self.assertEqual(wire.packets[0],wire.packets[1]);self.assertEqual(wire.accepted[1]['new_samples'],0)
        self.assertEqual(client.source_status()[5],10)
    def test_wrong_authenticated_ack_keeps_pending_cursor_and_recovers(self):
        client,wire=self.client();wire.bad_acks=1
        client.until(lambda:client.status()[2]==12)
        self.assertEqual(client.source_status()[5],0xffffffff);self.assertEqual(client.source_status()[0],3)
        client.until(lambda:client.status()[1]==1,delta=100)
        self.assertEqual(wire.packets[0],wire.packets[1])
    def test_previous_file_ack_cannot_complete_new_pending_file(self):
        client,wire=self.client({10:native_file(),11:native_file(range(12,24))})
        client.until(lambda:client.status()[1]==1);wire.stale_acks=1
        client.until(lambda:client.status()[2]==12)
        self.assertEqual((client.status()[1],client.source_status()[5]),(1,10))
        client.until(lambda:client.status()[1]==2,delta=100)
        self.assertEqual(wire.packets[1],wire.packets[2])
    def test_ambiguous_http_framing_and_failures_never_advance_source(self):
        headers=(
         b'HTTP/1.0 500 Error\r\nContent-Length: 140\r\n\r\n',
         b'HTTP/1.0 200 OK\r\nContent-Length: 140\r\nContent-Length: 140\r\n\r\n',
         b'HTTP/1.0 200 OK\r\nTransfer-Encoding: chunked\r\nContent-Length: 140\r\n\r\n',
         b'HTTP/1.0 200 OK\r\nContent-Type: text/plain\r\nContent-Length: 140\r\n\r\n',
         b'HTTP/1.0 200 OK\r\n'+b'A'*600)
        for header in headers:
            with self.subTest(header=header[:30]):
                client,wire=self.client();wire.header_override=header
                client.until(lambda:client.status()[3]>0)
                self.assertEqual(client.source_status()[5],0xffffffff);self.assertEqual(client.status()[1],0)
    def test_five_minute_pc_outage_retries_with_backoff_and_delivers_all_retained_files(self):
        files={10:native_file()};client,wire=self.client(files);wire.unavailable=True
        for _ in range(60):client.step(5000)
        files[11]=native_file(range(12,24));files[12]=native_file(range(24,36))
        self.assertEqual(client.status()[1],0);self.assertLess(wire.opens,12)
        wire.unavailable=False;client.until(lambda:client.status()[1]==3,delta=1000)
        self.assertEqual(len(self.store.saved_logs(MID,SERIAL)['files']),3)
    def test_clock_wrap_backoff_and_explicit_stop_do_not_replay_open(self):
        client,wire=self.client();client.now=0xfffff000;wire.unavailable=True
        client.until(lambda:client.status()[3]==1);opens=wire.opens
        client.step(4999);self.assertEqual(wire.opens,opens)
        client.step(1);self.assertEqual(wire.opens,opens+1)
        wire.unavailable=False;client.until(lambda:client.status()[4]==1,delta=100)
        client.call('rmlh_stop',ENGINE);closed=wire.closes
        for _ in range(20):client.step(10000)
        self.assertEqual(wire.closes,closed);self.assertEqual(client.status()[1],0)
    def test_stalled_socket_deadline_closes_once_and_preserves_packet(self):
        client,wire=self.client();wire.stall_reply=True
        client.until(lambda:client.status()[0]==5)
        client.step(120000);self.assertEqual((client.status()[2],wire.closes),(1,1))
        self.assertEqual(client.source_status()[5],0xffffffff)
    def test_maximum_saved_file_is_uploaded_byte_for_byte(self):
        # Fill the optional gzip FEXTRA field, inside the single gzip member.
        # The strict collector decoder intentionally rejects trailing padding.
        raw=native_file();extra=32768-len(raw)-2
        raw=raw[:3]+bytes([raw[3]|4])+raw[4:10]+struct.pack('<H',extra)+bytes(extra)+raw[10:]
        client,wire=self.client({10:raw});wire.send_width=256
        client.until(lambda:client.status()[1]==1,limit=600,delta=100)
        self.assertEqual(len(wire.packets[0]),32768+148)
        self.assertEqual(wire.packets[0][116:-32],raw)
        self.assertEqual(len(self.store.saved_logs(MID,SERIAL)['files']),1)
        self.assertEqual(client.source_reads,64)
        self.assertLess(STACK-client.highwater,4096)
    def test_application_restart_reimports_retained_files_without_duplicate_samples(self):
        files={10:native_file(),11:native_file(range(12,24))}
        first,wire=self.client(files);wire.send_width=256
        first.until(lambda:first.status()[1]==1)
        # A new MCU context has no persistent delivery cursor. The PC inbox
        # must survive reconstruction and authenticate duplicate file ACKs.
        self.store=CollectorStore(self.root/'native.sqlite3')
        second,wire2=self.client(files);wire2.send_width=256
        second.until(lambda:second.status()[1]==2)
        self.assertEqual((wire2.accepted[0]['new_files'],wire2.accepted[0]['new_samples']),(0,0))
        self.assertEqual(len(self.store.saved_logs(MID,SERIAL)['files']),2)
        self.assertEqual(self.store.boot_window(MID,SERIAL)[0][0]['samples'],24)
    def test_actual_pc_http_endpoint_accepts_real_arm_packets_and_durable_acks(self):
        listener=server('127.0.0.1',0,OnboardStore(self.root/'other.sqlite3'),
            {DEVICE:DeviceProfile(MID,KEY)},collector_store=self.store,collector_profiles=self.profiles,native_cleartext=True)
        self.addCleanup(listener.server_close)
        thread=threading.Thread(target=listener.serve_forever,daemon=True);thread.start();self.addCleanup(listener.shutdown)
        wire=SocketWire(listener.server_port);self.addCleanup(wire.close)
        client=ArmClient(self.build,{10:native_file(),11:native_file(range(12,24))},wire)
        client.until(lambda:client.status()[1]==2,limit=4000,real=True)
        self.assertEqual(len(self.store.saved_logs(MID,SERIAL)['files']),2)
        self.assertEqual(self.store.boot_window(MID,SERIAL)[0][0]['samples'],24)

if __name__=='__main__':unittest.main(verbosity=2)
