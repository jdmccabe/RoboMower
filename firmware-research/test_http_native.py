"""Compiled native lifecycle with selected unchanged SDK routines and PC inbox.

No hardware, firmware execution on a mower or private owner credentials. Pinned
private images are read only as local fixtures. Source files/keys are synthetic.
Explicit mocks: allocator/timer queue, transport/remote replies, physical encoder
and driver, power flags, original-handler forwarding and source filesystem.
"""
from hashlib import sha256
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest
ROOT=Path(__file__).resolve().parent
sys.path[:0]=[str(ROOT.parent),str(ROOT/'tools/firmware-analysis-deps')]
from unicorn import Uc,UC_ARCH_ARM,UC_MODE_THUMB,UC_MODE_MCLASS,UC_HOOK_CODE,UC_HOOK_MEM_WRITE,UC_PROT_READ,UC_PROT_EXEC
from unicorn import arm_const as arm
from keystone import Ks,KS_ARCH_ARM,KS_MODE_THUMB,KS_MODE_LITTLE_ENDIAN
from app.server.collector_store import CollectorStore,CollectorProfile
from app.server.test_collector_delivery import DEVICE,KEY,SERIAL,MID,native_file
from test_http_delivery import Wire
import prepare_http_native as patch
RETURN=0x081FF000
SOURCE_CB={name:0x081FF100+i*8 for i,name in enumerate(('select','read','close','reply'))}
REGS=(arm.UC_ARM_REG_R0,arm.UC_ARM_REG_R1,arm.UC_ARM_REG_R2,arm.UC_ARM_REG_R3)
POOL=0x20022AB4; BACKEND=0xC000031C; TOKEN=0x4C485432
NET=0xC06E11C0; CELL=0xC06E1530; DESC=0x20012000
BRIDGE=0xC07B1000; CONTEXT=0xC07C0000; RAM=0x20010000
ENTRY=0x20014000;PAYLOAD=0x20019000;OUTPUT=0x2001A000;STACK=0x2004F000
DEFAULT=0x080712E9; OLD_HOST=b'old-native-endpoint'.ljust(100,b'\0')

class NativeVM:
    image_cache={}
    def __init__(self,build,files=None,wire=None,hooks=True,ext_allocate=True,create_timer=True,heap_free=2048,device=DEVICE,key=KEY,serial=SERIAL):
        self.build=Path(build);m=json.loads((self.build/'manifest.json').read_bytes());blob=(self.build/'delivery.bin').read_bytes()
        assert sha256(blob).hexdigest()==m['sha256']
        for name,digest in m['source_sha256'].items():assert sha256((ROOT/'onboard_logger'/name).read_bytes()).hexdigest()==digest,name
        before=patch.BASELINE.read_bytes();assert sha256(before).hexdigest()==patch.BASE_SHA
        image_key=(m['sha256'],hooks)
        if image_key not in self.image_cache:self.image_cache[image_key]=patch.candidate(before,self.build)[0] if hooks else before
        image=self.image_cache[image_key]
        self.symbols=m['symbols'];self.lo=m['flash'];self.hi=self.lo+len(blob)
        self.cpu=c=Uc(UC_ARCH_ARM,UC_MODE_THUMB|UC_MODE_MCLASS);c.ctl_set_cpu_model(arm.UC_CPU_ARM_CORTEX_M4)
        c.mem_map(0x08000000,0x200000);c.mem_write(0x08000000,image);c.mem_write(self.lo,blob)
        c.mem_protect(0x08000000,0x200000,UC_PROT_READ|UC_PROT_EXEC)
        c.mem_map(0x20000000,0x60000);c.mem_map(0x10000000,0x10000);c.mem_map(0xC0000000,0x1000000)
        self.calls=[];self.depth=0;self.now=10000;self.cycles=0;self.highwater=STACK
        self.files=files or {};self.wire=wire;self.auto=False;self.events=[];self.links={};self.current=None;self.releases=0
        self.power=1;self.ready=1;self.fota=0;self.auto_value=0;self.ext_allocate=ext_allocate;self.create_timer=create_timer
        self.timer_accept=True;self.network_post=True;self.root_accept=True;self.root_port_accept=True
        self.peek_port=1;self.next_root=0;self.last_request=None;self.response=None
        self.pause_copy=False;self.paused=False
        c.mem_write(BACKEND,struct.pack('<I',DESC));c.mem_write(BACKEND+12,b'\1')
        c.mem_write(BACKEND+16,struct.pack('<II',0x80280202,POOL+28))
        c.mem_write(DESC+6,b'\1');c.mem_write(DESC+19,b'\0')
        c.mem_write(POOL+28,struct.pack('<5I',6,BACKEND,0x08070719,0x4567,5000)+bytes([0,1,0,1,1,0,0,0]))
        c.mem_write(POOL+395*28+4,b'\1')
        c.mem_write(0x20009698,struct.pack('<6I',0x200096B0,0,0x2001DEA8,heap_free,heap_free,0x80000000))
        c.mem_write(0x200096B0,struct.pack('<II',0x2001DEA8,128))
        c.mem_write(NET,struct.pack('<IBBH',2,1,0,31)+struct.pack('<I',DEFAULT))
        c.mem_write(NET+0x34,struct.pack('<H',443)+OLD_HOST)
        c.mem_write(NET+0xBC,struct.pack('<I20sI',51,b'WifiBle',5))
        c.mem_write(CELL,struct.pack('<IBBH',5,0,0,35))
        # Preserve an unrelated native RPC protocol callback and acquire only RAW2.
        c.mem_write(0x20038960,struct.pack('<B3xI',1,0x08038E23))
        c.mem_write(0x2002B190,struct.pack('<I',0x1234))
        c.hook_add(UC_HOOK_CODE,self.hook);c.hook_add(UC_HOOK_MEM_WRITE,self.write_guard)
        size=self.call('rmld_context_bytes')
        c.mem_write(BRIDGE,struct.pack('<8I',0x31444D52,32+size,0,0,0,0,0,0))
        c.mem_write(RAM+0x100,device);c.mem_write(RAM+0x120,key)
        c.mem_write(RAM,struct.pack('<3I',RAM+0x100,RAM+0x120,serial))
        c.mem_write(RAM+0x20,struct.pack('<4I',*[SOURCE_CB[n]|1 for n in ('select','read','close')],123))
        assert self.call('rmld_init',BRIDGE+32,RAM,RAM+0x20)==1
        self.context=self.call('rmlt_context');assert self.context in (0,CONTEXT)
    def u32(self,a):return int.from_bytes(self.cpu.mem_read(a,4),'little')
    def byte(self,a):return self.cpu.mem_read(a,1)[0]
    def put(self,a,v):self.cpu.mem_write(a,struct.pack('<I',v))
    def reg(self,i):return self.cpu.reg_read(REGS[i])
    def finish(self,value=1):
        self.cpu.reg_write(arm.UC_ARM_REG_R0,value&0xffffffff)
        self.cpu.reg_write(arm.UC_ARM_REG_PC,self.cpu.reg_read(arm.UC_ARM_REG_LR))
    def write_guard(self,c,access,a,n,v,u):
        allowed=(BRIDGE<=a and a+n<0xC07D0000 or STACK-16384<=a and a+n<=STACK or
                 RAM<=a and a+n<=RAM+0x1000 or OUTPUT<=a and a+n<=OUTPUT+1024 or
                 POOL<=a and a+n<=POOL+395*28 or 0x20038960<=a and a+n<=0x20038978 or
                 BACKEND+24<=a and a+n<=BACKEND+36 or NET+8<=a and a+n<=NET+12 or
                 NET+0x34<=a and a+n<=NET+0x9A or ENTRY<=a and a+n<=ENTRY+28)
        assert allowed,('Unexpected integration write',hex(a),hex(c.reg_read(arm.UC_ARM_REG_PC)))
        if STACK-8192<=a<STACK:self.highwater=min(self.highwater,a)
    def hook(self,c,a,n,u):
        if a==RETURN:self.done=True;c.emu_stop();return
        if self.lo<=a<self.hi:return
        if a==0x080201B4 and self.pause_copy:
            self.paused=True;c.emu_stop();return
        r=[self.reg(i) for i in range(4)];value=1
        if a in SOURCE_CB.values():
            name=next(k for k,v in SOURCE_CB.items() if v==a)
            if name=='select':
                candidates=[k for k in sorted(self.files) if r[1]==0xffffffff or k>r[1]]
                if candidates:self.put(r[2],candidates[0]);self.put(r[3],len(self.files[candidates[0]]))
                else:value=0
            elif name=='read':
                size,out=struct.unpack('<2I',bytes(c.mem_read(c.reg_read(arm.UC_ARM_REG_SP),8)))
                raw=self.files[r[1]][r[2]:r[2]+size];assert len(raw)==size
                c.mem_write(r[3],raw);self.put(out,size)
            elif name=='reply':self.response=(r[1],bytes(c.mem_read(r[3],r[2])) if r[2] else b'')
            self.finish(value);return
        if a==0x08080342:self.calls.append(('native_counter',*r));self.finish(1);return
        if a==0x081F13D4:self.finish(BRIDGE);return
        if a==0x0804157A:self.depth+=1;self.finish();return
        if a==0x0804158A:self.depth-=1;self.finish();return
        if a==0x08044B12:
            self.calls.append(('allocate',r[0]));self.finish(CONTEXT if self.ext_allocate else 0);return
        if a==0x08044DC8:self.calls.append(('free',r[0]));self.finish();return
        if a==0x08036954:
            assert r[0]==0 and r[1]==CONTEXT
            if self.create_timer:
                c.mem_write(POOL,struct.pack('<5I',r[0],r[1],r[2],0x9991,100)+bytes([6,1,0,0,0,0,0,0]))
            self.finish(POOL if self.create_timer else 0);return
        if a==0x0803E9B0:self.finish(self.now);return
        if a==0x0803EB66:self.finish(self.power);return
        if a==0x080872FC:self.finish(self.ready);return
        if a==0x0810420A:self.finish(self.fota);return
        if a==0x08071BA6:assert r[0]==2;self.finish(100);return
        if a==0x08071AD0:assert r[:2]==[0x1C0,2];self.finish(200);return
        if a==0x080380A4:
            assert r==[0x1F1,200,100,1]
            if self.auto_value is not None:
                out=self.u32(c.reg_read(arm.UC_ARM_REG_SP));c.mem_write(out,bytes([self.auto_value]))
            self.finish(int(self.auto_value is not None));return
        if a==DEFAULT&~1:
            self.calls.append(('default_callback',r[0],r[1]));self.finish();return
        if a==0x08041F3A:
            wait=self.u32(c.reg_read(arm.UC_ARM_REG_SP));assert wait==0 and r[0]==0x4567 and r[1] in (3,4)
            self.calls.append(('timer',r[1],r[2],wait));self.finish(int(self.timer_accept));return
        if a in (patch.HOOKS[0][2],patch.HOOKS[1][2],patch.HOOKS[2][2]):
            self.calls.append(('original',a,*r[:3]));self.finish(77);return
        if a==0x080423DC:
            assert r[0]==NET+0x36 and r[2]==100
            c.mem_write(r[0],bytes(c.mem_read(r[1],100)));self.finish(r[0]);return
        if a==0x0806082C:
            assert r[0]==31 and r[1] in (0x113e4,0x213e4)
            name='open' if r[1]==0x113e4 else 'disconnect'
            self.calls.append((name,self.owners(),self.u32(NET+8)))
            if self.network_post and self.auto:
                if name=='open':
                    okay=self.wire is not None and self.wire.open()==1
                    self.events.append(('net',0x01f20002 if okay else 0x01f20003,2 if okay else 0))
                else:
                    if self.wire:self.wire.close()
                    self.events.append(('net',0x01f20004,0))
            self.finish(int(self.network_post));return
        if a==0x08035FDC:
            assert r[0]==0x200383B8,hex(r[0]);self.finish(self.links.get(r[1],0));return
        if a==0x080473C8:self.finish(0xffffffff);return
        if a==0x0803A3E8:
            assert r[0]==51 and bytes(c.mem_read(r[1],8))==b'WifiBle\0'
            assert r[2]==self.symbols['rmlt_link_event']|1
            self.calls.append(('root_open',r[3]));self.next_root=r[3]
            if self.root_accept:
                self.links[r[3]]=ENTRY;c.mem_write(ENTRY,struct.pack('<7I',0,r[3],0,1,0,2048,r[2]))
                if self.auto:self.events.append(('link',0x00CB0005,r[3]))
            self.finish(int(self.root_accept));return
        if a==0x0803A4AE:
            assert r[0] in self.links and r[1]==5
            self.calls.append(('route',r[0],r[1]))
            if self.root_port_accept and self.auto:self.events.append(('link',0x00CB000D,r[0]))
            self.finish(int(self.root_port_accept));return
        if a==0x0803A4F0:
            assert r[0] in self.links and self.u32(self.links[r[0]]+24)==self.symbols['rmlt_link_event']|1
            self.calls.append(('root_close',r[0]));del self.links[r[0]];self.finish();return
        if a==0x0803722E:
            assert r[:2]==[0x1234,0];self.finish();return
        if a==0x080371F8:assert r[0]==0x1234;self.finish();return
        if a==0x08046B10:
            pointer,out=struct.unpack('<2I',bytes(c.mem_read(c.reg_read(arm.UC_ARM_REG_SP),8)))
            assert r[:3]==[0xFD,self.next_root,1]
            self.pending=bytes(c.mem_read(pointer,r[3]));self.pending_encoded=len(self.pending)+12
            self.put(out,self.pending_encoded);self.finish();return
        if a==0x0804815E:
            assert r==[1,self.pending_encoded,0x2002A990,r[3]]
            self.finish(self.pending_encoded);return
        if a==0x08058930:
            h=struct.unpack('<IIB3x',bytes(c.mem_read(r[1],12)));raw=bytes(c.mem_read(r[2],r[3]))
            assert r[0]==1 and h==(0xFD,self.next_root,1) and raw==self.pending
            assert self.wire is not None and self.wire.write(raw)==len(raw)
            self.finish();return
        if a==0x080477EE:
            assert self.current is not None
            self.put(r[0],self.peek_port);c.mem_write(r[1],struct.pack('<IIB3x',0xFD,self.next_root,1))
            self.put(r[2],len(self.current));self.put(r[3],PAYLOAD);c.mem_write(PAYLOAD,self.current)
            self.finish();return
        if a==0x08047878:
            assert self.current is not None;self.current=None;self.releases+=1;self.finish();return
        allowed=((0x081EA700,0x081EA720),(0x0806F026,0x0806F044),(0x080718E0,0x08071948),(0x0808730C,0x0808738A),(0x080875C2,0x080875CE),
                 (0x08087EA8,0x08087EE6),(0x0803A2A2,0x0803A2F2),(0x0803AA02,0x0803AA26),
                 (0x0803A6B8,0x0803A734),(0x0803AC8E,0x0803ACC0),(0x080201B4,0x0802022A),
                 *((at,at+4) for at,_,_ in patch.HOOKS))
        assert any(lo<=a<hi for lo,hi in allowed),('Unmodeled native call',hex(a),r)
    def call(self,name,*args,**kwargs):return self.call_address(self.symbols[name],*args,**kwargs)
    def call_address(self,address,*args,stack=STACK,allow_pause=False):
        c=self.cpu;self.done=False
        for reg,value in zip(REGS,(*args,0,0,0,0)):c.reg_write(reg,value)
        c.reg_write(arm.UC_ARM_REG_SP,stack);c.reg_write(arm.UC_ARM_REG_LR,RETURN|1)
        c.emu_start(address|1,RETURN+4,count=30000000,timeout=15000000)
        if allow_pause and self.paused and not self.done:return None
        assert self.done and c.reg_read(arm.UC_ARM_REG_SP)==stack,('Return/stack',hex(c.reg_read(arm.UC_ARM_REG_PC)))
        assert self.depth==0
        return c.reg_read(arm.UC_ARM_REG_R0)
    def owners(self):return struct.unpack('<3I',bytes(self.cpu.mem_read(BACKEND+24,12)))
    def status(self):
        self.cpu.mem_write(RAM+0x300,struct.pack('<2I',TOKEN,64))
        self.cpu.mem_write(RAM+0x320,struct.pack('<I4HI',0x123,4826,4,0,8,RAM+0x300))
        self.response=None;self.call('rmlt_status_get',RAM+0x320,SOURCE_CB['reply']|1)
        assert self.response[0]==0 and len(self.response[1])==68
        return struct.unpack('<17I',self.response[1])[1:]
    def control(self):self.call('rmlt_control_step',CONTEXT,self.now)
    def open(self):assert self.call('rmlt_io_open',CONTEXT)==1;self.control()
    def net(self,event,state):
        self.put(NET+0xB8,state);self.call('rmlt_net_event',event,2)
    def link(self,event):self.call('rmlt_link_event',event,self.next_root)
    def ready_manual(self):
        self.open();self.net(0x01F20002,2);self.control();self.link(0x00CB0005)
        self.control();self.link(0x00CB000D);self.control();assert self.status()[2]==5
    def source_status(self):
        self.call('rmld_status',BRIDGE+32,OUTPUT);return struct.unpack('<8I',bytes(self.cpu.mem_read(OUTPUT,32)))
    def drain(self):
        while self.events:
            kind,event,arg=self.events.pop(0)
            if kind=='net':self.net(event,arg)
            else:self.call('rmlt_link_event',event,arg)
        if self.wire and hasattr(self.wire,'pump'):self.wire.pump()
        if self.wire and self.wire.response and self.links:
            raw=bytes(self.wire.response);self.wire.response.clear()
            for offset in range(0,len(raw),37):
                self.current=raw[offset:offset+37];self.link(0x00CB0000);assert self.current is None
    def tick(self,delta=5000):
        self.now=(self.now+delta)&0xffffffff;self.cycles+=1
        self.cpu.reg_write(arm.UC_ARM_REG_R6,3<<8);self.cpu.reg_write(arm.UC_ARM_REG_R7,self.cycles)
        self.call_address(0x081EA700);self.drain()
    def until(self,predicate,limit=120):
        for _ in range(limit):
            self.tick()
            if predicate():return
        raise AssertionError(('Native integration did not reach expected behavior',self.status(),self.calls[-12:]))

class NativeIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.build=Path(os.environ['RML_NATIVE_BUILD']).resolve()
    def setUp(self):
        parent=ROOT.parent/'app/private/test-workspaces';parent.mkdir(parents=True,exist_ok=True)
        temp=tempfile.TemporaryDirectory(dir=parent);self.addCleanup(temp.cleanup);self.root=Path(temp.name)
        self.store=CollectorStore(self.root/'native.sqlite3');self.profiles={DEVICE:CollectorProfile(MID,SERIAL,KEY)}
    def vm(self,**kwargs):return NativeVM(self.build,**kwargs)
    def test_actual_maintenance_shim_reaches_http_tick_and_preserves_counter_call(self):
        vm=self.vm();vm.cpu.reg_write(arm.UC_ARM_REG_R6,3<<8);vm.cpu.reg_write(arm.UC_ARM_REG_R7,7)
        self.assertEqual(vm.call_address(0x081EA700,0x111,0x222,0x333,0x444),1)
        self.assertEqual(vm.status()[15],7)
        self.assertIn(('native_counter',0x111,0x222,0x333,0x444),vm.calls)
        vm.cpu.reg_write(arm.UC_ARM_REG_R6,2<<8);vm.cpu.reg_write(arm.UC_ARM_REG_R7,8)
        self.assertEqual(vm.call_address(0x081EA700,0x111,0x222,0x333,0x444),1)
        self.assertEqual(vm.status()[15],7)  # Other actions retain native behavior.

    def test_component_without_installed_hooks_cannot_claim_or_open(self):
        vm=self.vm(hooks=False);vm.open()
        self.assertEqual(vm.owners(),(0,0,0));self.assertEqual(vm.status()[4],1)
        self.assertFalse(any(c[0] in ('open','timer') for c in vm.calls))
    def test_claim_owns_before_real_native_connect_stages_the_target(self):
        vm=self.vm();vm.open()
        self.assertEqual(vm.owners(),(TOKEN,0,0));self.assertEqual(vm.status()[3],1)
        self.assertEqual(bytes(vm.cpu.mem_read(NET+0x36,100)),b'192.168.50.10'.ljust(100,b'\0'))
        self.assertEqual(int.from_bytes(vm.cpu.mem_read(NET+0x34,2),'little'),59748)
        opened=next(c for c in vm.calls if c[0]=='open');self.assertEqual(opened[1],(TOKEN,0,0))
        self.assertEqual(next(c for c in vm.calls if c[0]=='timer'),('timer',3,0,0))
    def test_native_admission_and_queued_dispatch_are_blocked_only_for_owned_role(self):
        vm=self.vm();vm.open();calls=len(vm.calls)
        self.assertEqual(vm.call_address(0x0806F044,2,0x777),0)
        self.assertEqual(vm.call_address(0x08070718,BACKEND,0x123,0x456),0)
        self.assertEqual(vm.owners(),(TOKEN,0,0));self.assertFalse(any(c[0]=='original' for c in vm.calls[calls:]))
        self.assertEqual(vm.call_address(0x0806F044,3,0x777),77)
        self.assertEqual(vm.call_address(0x08070718,BACKEND+0x18C,0x123,0x456),77)
    def test_full_http_pipeline_imports_multiple_files_without_operator_or_rpc(self):
        wire=Wire(self.store,self.profiles);wire.send_width=256
        vm=self.vm(files={10:native_file(),11:native_file(range(12,24))},wire=wire);vm.auto=True
        vm.until(lambda:vm.status()[10]==2 and vm.status()[2]==0)
        self.assertEqual(len(self.store.saved_logs(MID,SERIAL)['files']),2)
        self.assertEqual(self.store.boot_window(MID,SERIAL)[0][0]['samples'],24)
        self.assertEqual(vm.owners(),(0,0,0));self.assertEqual(vm.u32(NET+8),DEFAULT)
        self.assertEqual(bytes(vm.cpu.mem_read(NET+0x36,100)),OLD_HOST)
        self.assertEqual(sum(c[0]=='open' for c in vm.calls),2)
        self.assertEqual(sum(c[0]=='disconnect' for c in vm.calls),2)


    def test_foreign_tls_busy_unavailable_and_unproven_auto_are_refused_without_network(self):
        for kind in ('foreign','tls_reported','tls_requested','socket_busy','backend_busy','unavailable','cellular_busy','auto_unknown','auto_on','bad_location','bad_timer','power','fota'):
            with self.subTest(kind=kind):
                vm=self.vm();before_rpc=bytes(vm.cpu.mem_read(0x20038960,8))
                if kind=='foreign':vm.put(BACKEND+24,0x777)
                elif kind=='tls_reported':vm.cpu.mem_write(NET+0xD9,b'\1')
                elif kind=='tls_requested':vm.cpu.mem_write(NET+0x9E,b'\1')
                elif kind=='socket_busy':vm.put(NET+0xB8,2)
                elif kind=='backend_busy':vm.cpu.mem_write(BACKEND+12,b'\6')
                elif kind=='unavailable':vm.cpu.mem_write(NET+4,b'\0')
                elif kind=='cellular_busy':vm.cpu.mem_write(CELL+4,b'\1');vm.put(CELL+0xB8,2)
                elif kind in ('auto_unknown','auto_on'):
                    vm.cpu.mem_write(DESC+19,b'\1');vm.auto_value=None if kind=='auto_unknown' else 1
                elif kind=='bad_location':vm.put(NET+0xD4,13)
                elif kind=='bad_timer':vm.put(POOL+28+16,100)
                elif kind=='power':vm.power=4
                else:vm.fota=1
                prior=vm.owners();vm.open()
                self.assertEqual(vm.owners(),prior);self.assertEqual(vm.u32(NET+8),DEFAULT)
                self.assertFalse(any(c[0] in ('open','timer') for c in vm.calls))
                self.assertEqual(bytes(vm.cpu.mem_read(0x20038960,8)),before_rpc)
    def test_root_ready_requires_both_hello_and_raw_route_ack(self):
        vm=self.vm();vm.open();self.assertEqual(vm.call('rmlt_io_connected',CONTEXT),0)
        vm.net(0x01F20002,2);vm.control();self.assertEqual(vm.status()[2],3)
        vm.link(0x00CB0005);vm.control();self.assertEqual(vm.status()[2],4)
        self.assertEqual(vm.call('rmlt_io_connected',CONTEXT),0)
        vm.link(0x00CB000D);vm.control();self.assertEqual(vm.call('rmlt_io_connected',CONTEXT),1)
        self.assertEqual(vm.byte(ENTRY+16),2)
    def test_close_keeps_owner_until_disconnected_ack_and_restores_only_saved_runtime_target(self):
        vm=self.vm();vm.ready_manual();vm.call('rmlt_io_close',CONTEXT);vm.control()
        self.assertEqual(vm.owners(),(TOKEN,0,0));self.assertEqual(vm.status()[2],6)
        for _ in range(3):vm.control()
        self.assertEqual(sum(c[0]=='root_close' for c in vm.calls),1)
        self.assertEqual(sum(c[0]=='disconnect' for c in vm.calls),1)
        vm.net(0x01F20006,0);vm.control();self.assertEqual(vm.owners(),(TOKEN,0,0))
        vm.net(0x01F20004,0);vm.control();self.assertEqual(vm.owners(),(0,0,0))
        self.assertEqual(vm.u32(NET+8),DEFAULT)
        self.assertEqual(bytes(vm.cpu.mem_read(NET+0x36,100)),OLD_HOST)
        self.assertEqual(int.from_bytes(vm.cpu.mem_read(NET+0x34,2),'little'),443)
        self.assertIn(('timer',4,5000,0),vm.calls)
    def test_known_disconnect_queue_refusal_retries_but_accepted_close_is_not_replayed(self):
        vm=self.vm();vm.ready_manual();vm.network_post=False;vm.call('rmlt_io_close',CONTEXT);vm.control()
        self.assertEqual(vm.owners(),(TOKEN,0,0));vm.network_post=True;vm.control()
        posts=sum(c[0]=='disconnect' for c in vm.calls);vm.control()
        self.assertEqual(sum(c[0]=='disconnect' for c in vm.calls),posts)
        vm.net(0x01F20004,0);vm.control();self.assertEqual(vm.owners(),(0,0,0))
    def test_full_timer_queue_defers_release_after_socket_close(self):
        vm=self.vm();vm.ready_manual();vm.call('rmlt_io_close',CONTEXT);vm.control();vm.net(0x01F20004,0)
        vm.timer_accept=False;vm.control();self.assertEqual(vm.owners(),(TOKEN,0,0))
        self.assertEqual(vm.u32(NET+8),vm.symbols['rmlt_net_event']|1)
        vm.timer_accept=True;vm.control();self.assertEqual(vm.owners(),(0,0,0))
    def test_pause_queue_refusal_never_opens_network_and_can_cleanly_release(self):
        vm=self.vm();vm.timer_accept=False;vm.open()
        self.assertFalse(any(c[0]=='open' for c in vm.calls));self.assertEqual(vm.owners(),(TOKEN,0,0))
        vm.timer_accept=True;vm.control();self.assertEqual(vm.owners(),(0,0,0))
        self.assertEqual(vm.u32(NET+8),DEFAULT)
    def test_no_files_never_opens_or_touches_native_backend(self):
        vm=self.vm()
        for _ in range(30):vm.tick()
        self.assertFalse(any(c[0] in ('open','timer','root_open') for c in vm.calls))
        self.assertEqual(vm.owners(),(0,0,0));self.assertEqual(vm.status()[9],0)
    def test_unexpected_foreign_target_or_callback_is_not_disconnected_or_overwritten(self):
        for kind in ('host','callback','client'):
            vm=self.vm();vm.ready_manual()
            if kind=='host':vm.cpu.mem_write(NET+0x36,b'foreign-native-target'.ljust(100,b'\0'))
            elif kind=='callback':vm.put(NET+8,0x08070001)
            else:vm.put(BACKEND+28,0x777)
            target=bytes(vm.cpu.mem_read(NET+0x36,100));callback=vm.u32(NET+8)
            vm.call('rmlt_io_close',CONTEXT);vm.control()
            self.assertFalse(any(c[0]=='disconnect' for c in vm.calls))
            self.assertEqual(bytes(vm.cpu.mem_read(NET+0x36,100)),target)
            self.assertEqual(vm.u32(NET+8),callback if kind=='callback' else DEFAULT)
            self.assertNotIn(TOKEN,vm.owners())
            if kind=='client':self.assertIn(0x777,vm.owners())
    def test_oversized_or_full_owned_receive_is_consumed_without_overflow(self):
        vm=self.vm();vm.ready_manual();vm.current=b'x'*769;vm.link(0x00CB0000)
        self.assertIsNone(vm.current);self.assertEqual(vm.releases,1);self.assertNotEqual(vm.status()[4],0)
        vm=self.vm();vm.ready_manual()
        for raw in (b'a'*384,b'b'*384,b'c'):
            vm.current=raw;vm.link(0x00CB0000);self.assertIsNone(vm.current)
        self.assertEqual(vm.releases,3);self.assertEqual(vm.status()[8],768)
        self.assertNotEqual(vm.status()[4],0)
    def test_link_id_collision_never_reinitializes_or_closes_foreign_link(self):
        vm=self.vm();vm.open();vm.links[0x80280281]=ENTRY
        vm.cpu.mem_write(ENTRY,struct.pack('<7I',0,0x80280281,0,1,0,2048,0x08070001))
        vm.net(0x01F20002,2);vm.control();self.assertEqual(vm.status()[4],10)
        vm.call('rmlt_io_close',CONTEXT);vm.control()
        self.assertFalse(any(c[0] in ('root_open','root_close') for c in vm.calls))
        self.assertIn(0x80280281,vm.links)
    def test_queued_backend_event_yields_then_native_calls_forward_after_retirement(self):
        vm=self.vm();vm.ready_manual();vm.call_address(0x08070718,BACKEND,0x1234,0x5678)
        self.assertEqual(vm.status()[13],1);vm.control();vm.net(0x01F20004,0);vm.control()
        self.assertEqual(vm.call_address(0x0806F044,2,0x777),77)
        self.assertEqual(vm.call_address(0x08070718,BACKEND,0x1234,0x5678),77)
        self.assertEqual(vm.call('rmlt_io_open',CONTEXT),0xffffffff)  # Yield cooldown.
    def test_allocation_and_timer_failure_leave_no_claim(self):
        for kwargs in (dict(ext_allocate=False),dict(create_timer=False),dict(heap_free=0)):
            with self.subTest(kwargs=kwargs):
                vm=self.vm(**kwargs);self.assertEqual(vm.context,0)
                self.assertEqual(vm.owners(),(0,0,0));self.assertEqual(vm.status()[2],0)
                self.assertFalse(any(c[0]=='open' for c in vm.calls))
                if kwargs.get('create_timer') is False:self.assertIn(('free',CONTEXT),vm.calls)
    def test_pc_outage_retains_source_and_uploads_backlog_when_it_returns(self):
        files={10:native_file()};wire=Wire(self.store,self.profiles);wire.send_width=256;wire.unavailable=True
        vm=self.vm(files=files,wire=wire);vm.auto=True
        for _ in range(60):vm.tick()
        self.assertEqual(vm.status()[10],0);self.assertEqual(vm.source_status()[5],0xffffffff)
        files[11]=native_file(range(12,24));files[12]=native_file(range(24,36));wire.unavailable=False
        vm.until(lambda:vm.status()[10]==3 and vm.status()[2]==0,limit=120)
        self.assertEqual(self.store.boot_window(MID,SERIAL)[0][0]['samples'],36)
    def test_lost_ack_after_durable_commit_retransmits_identical_packet(self):
        wire=Wire(self.store,self.profiles);wire.send_width=256;wire.drop_acks=1
        vm=self.vm(files={10:native_file()},wire=wire);vm.auto=True
        vm.until(lambda:vm.status()[10]==1 and vm.status()[2]==0,limit=160)
        self.assertEqual(wire.packets[0],wire.packets[1]);self.assertEqual(wire.accepted[1]['new_samples'],0)
        self.assertEqual(self.store.boot_window(MID,SERIAL)[0][0]['samples'],12)
    def test_rx_inflight_blocks_close_until_native_copy_returns(self):
        vm=self.vm();vm.ready_manual();vm.current=b'response-fragment';vm.pause_copy=True
        vm.call('rmlt_link_event',0x00CB0000,vm.next_root,allow_pause=True)
        self.assertTrue(vm.paused);saved=vm.cpu.context_save();before=len(vm.calls)
        vm.call('rmlt_io_close',CONTEXT,stack=STACK-8192)
        vm.call('rmlt_control_step',CONTEXT,vm.now,stack=STACK-8192)
        self.assertFalse(any(c[0] in ('root_close','disconnect') for c in vm.calls[before:]))
        vm.cpu.context_restore(saved);vm.pause_copy=False;vm.done=False
        pc=vm.cpu.reg_read(arm.UC_ARM_REG_PC);vm.cpu.emu_start(pc|1,RETURN+4,count=100000)
        self.assertTrue(vm.done);self.assertIsNone(vm.current)
        vm.control();self.assertTrue(any(c[0]=='root_close' for c in vm.calls[before:]))

if __name__=='__main__':unittest.main(verbosity=2)
