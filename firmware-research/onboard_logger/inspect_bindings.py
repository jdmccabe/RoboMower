"""Pinned native ABI evidence only. Never connects, changes an image or installs."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys

ROOT=Path(__file__).resolve().parent
IMAGE=ROOT.parent/'private/wireless-image-verification-20261030/artifacts/candidate-full.bin'
MODEL=ROOT.parent/'private/main-p21na-112-3-model.json'
IMAGE_SHA='0ec500488b7d636d635343cae0c2ccfb9d771582010e3ca7a86fb71c8a28ba45'
MODEL_SHA='02854e2f6a71734f86e19d0a6849434e6bc3e3fe7ef35f8717ed7166df9753b6'
BASE=0x08000000
sys.path.insert(0,str(ROOT.parent/'tools/firmware-analysis-deps'))
from capstone import Cs,CS_ARCH_ARM,CS_MODE_THUMB
from unicorn import Uc,UC_ARCH_ARM,UC_MODE_THUMB,UC_MODE_MCLASS,UC_HOOK_CODE,UC_HOOK_MEM_WRITE,UC_PROT_READ,UC_PROT_EXEC
from unicorn.arm_const import UC_CPU_ARM_CORTEX_M4,UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3,UC_ARM_REG_SP,UC_ARM_REG_LR,UC_ARM_REG_PC

RETURN=0x081ff000;CALLBACK=RETURN+4;STACK=0x2004f000;OUTPUT=0x20010000


def digest(raw):return hashlib.sha256(raw).hexdigest()


def load():
    image=IMAGE.read_bytes();model=MODEL.read_bytes()
    if len(image)!=0x200000 or digest(image)!=IMAGE_SHA or digest(model)!=MODEL_SHA:
        raise RuntimeError('Exact accepted archive image and metadata required; no hardware read is attempted.')
    return image,json.loads(model)['body']


class NativeFixture:
    def __init__(self,image):
        c=self.cpu=Uc(UC_ARCH_ARM,UC_MODE_THUMB|UC_MODE_MCLASS);c.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_M4)
        c.mem_map(BASE,0x200000,UC_PROT_READ|UC_PROT_EXEC);c.mem_write(BASE,image)
        c.mem_map(0x20000000,0x50000)
        self.done=False;self.callback_bytes=None
        c.hook_add(UC_HOOK_CODE,self.hook,begin=RETURN,end=CALLBACK)
        c.hook_add(UC_HOOK_MEM_WRITE,self.write)

    def write(self,c,access,address,size,value,data):
        assert OUTPUT<=address and address+size<=OUTPUT+12 or STACK-1024<=address and address+size<=STACK,hex(address)

    def hook(self,c,address,size,data):
        if address==RETURN:self.done=True;c.emu_stop()
        elif address==CALLBACK:
            assert c.reg_read(UC_ARM_REG_R1)==0
            count=c.reg_read(UC_ARM_REG_R2);pointer=c.reg_read(UC_ARM_REG_R3)
            assert 0<count<=12
            self.callback_bytes=bytes(c.mem_read(pointer,count));c.reg_write(UC_ARM_REG_PC,c.reg_read(UC_ARM_REG_LR))

    def call(self,address,*args):
        c=self.cpu
        for reg,value in zip((UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3),(*args,0,0,0,0)):c.reg_write(reg,value)
        c.reg_write(UC_ARM_REG_SP,STACK);c.reg_write(UC_ARM_REG_LR,RETURN|1)
        c.emu_start(address|1,RETURN+8,count=10000,timeout=100000)
        assert self.done and c.reg_read(UC_ARM_REG_SP)==STACK,'Native fixture did not return'
        return c.reg_read(UC_ARM_REG_R0)


def inspect():
    image,model=load();decoder=Cs(CS_ARCH_ARM,CS_MODE_THUMB)
    wanted={'Scheduler.GetHeapStats','Scheduler.GetTaskInformation','FileSystem.Open','FileSystem.Close','FileSystem.Read','FileSystem.Write',
        'Network.ConnectToHost','Network.GetNumberOfSockets','Orientation.GetOrientation','LocalPosition.GetCoordinate'}
    methods={}
    for method in model['methods']:
        name=method['family']+'.'+method['command']
        if name not in wanted:continue
        protocol={p['key']:int(p['value']) for p in method['protocol']}
        needle=struct.pack('<HH',protocol['msgType'],protocol['subCmd']);offset=0;entries=[]
        while (offset:=image.find(needle,offset))>=0:
            if offset%4==0 and offset+12<=len(image):
                pointer=struct.unpack_from('<I',image,offset+4)[0]
                if pointer&1 and BASE+0x20000<=pointer<0x081af80e:entries.append((BASE+offset,pointer&~1))
            offset+=1
        if len(entries)!=1:raise RuntimeError('Ambiguous candidate dispatch record: '+name)
        table,handler=entries[0]
        # This bounded window is evidence, not a reconstructed function CFG.
        window=image[handler-BASE:handler-BASE+72]
        calls=[i.op_str for i in decoder.disasm(window,handler) if i.mnemonic=='bl']
        methods[name]={'operation':[protocol['msgType'],protocol['subCmd']],'dispatch_record':hex(table),
            'handler':hex(handler),'handler_prefix_bytes':72,'handler_prefix_sha256':digest(window),
            'direct_calls_in_prefix':calls,'metadata_login_levels':method['loginLevels'],
            'qualification':'Dispatch/address evidence only; not permission, safe task context or complete callable ABI.'}
    assert set(methods)==wanted
    # The unchanged scheduler adapter writes three u32 output pointers. Only the
    # heap-statistic RAM values below are synthetic; no native code is replaced.
    heap_global=struct.unpack_from('<I',image,0x08042744-BASE)[0]
    assert heap_global==0x20009698
    for free,minimum in ((0,0),(1024,768),(32768,16384)):
        native=NativeFixture(image)
        native.cpu.mem_write(heap_global+12,struct.pack('<II',free,minimum))
        assert native.call(0x08036c38,OUTPUT,OUTPUT+4,OUTPUT+8)==1
        assert struct.unpack('<III',bytes(native.cpu.mem_read(OUTPUT,12)))==(0x14800,free,minimum)
    # This pure lookup does not dereference its external-memory context table.
    proxy_base=struct.unpack_from('<I',image,0x08087f1c-BASE)[0]
    order={0:0,1:1,2:2,6:3,3:4,4:5,5:6,7:7};mapping={}
    for socket in (*range(12),0xffffffff):
        native=NativeFixture(image);pointer=native.call(0x08087ea8,socket)
        assert pointer==(proxy_base+8+order[socket]*0xdc if socket in order else 0)
        mapping[str(socket)]=hex(pointer)
    native=NativeFixture(image);native.call(int(methods['Network.GetNumberOfSockets']['handler'],16),OUTPUT,CALLBACK|1)
    assert native.callback_bytes==struct.pack('<I',11)
    fmt,length,checksum,footer_sum=struct.unpack_from('<IIII',image,0x1fff00)
    assert fmt==1 and sum(image[0x20000:0x20000+length])==checksum and sum(image[0x1fff00:0x1fff0c])==footer_sum
    end=BASE+0x20000+length;erased=image[end-BASE:0x1fff00]
    assert erased==b'\xff'*len(erased)
    sockets=next(t['enums'] for t in model['types'] if t['name']=='tINetwork_Socket')
    return {'status':'PINNED_NATIVE_ABI_RESEARCH_NOT_INSTALLABLE','image_sha256':IMAGE_SHA,'metadata_sha256':MODEL_SHA,
        'inspector_sha256':digest(Path(__file__).read_bytes()),'methods':methods,
        'native_execution':{'heap_adapter_cases':3,'socket_lookup_cases':13,'socket_count_handler_cases':1,
            'configured_heap_bytes':0x14800,'heap_stats_global':hex(heap_global),'runtime_free_heap':'NOT_READ',
            'proxy_context_base':hex(proxy_base),'proxy_context_bytes':0xdc,'proxy_lookup':mapping,
            'generic_socket_count_reply':11,'socket_enum':{s['value']:s['key'] for s in sockets},
            'interpretation':'The generic query replies 11, but this proxy resolves only 0..7. IDs 8..10 are not proven spare Wi-Fi sockets. All eight named IDs have vendor roles.',
            'fixture':'Fresh Cortex-M4 emulator per case; exact image; synthetic heap counters and isolated output/stack RAM. No scheduler, file system, transport or physical mower is running.'},
        'flash':{'app_end':hex(end),'erased_bytes_before_footer':len(erased),'qualification':'Unused flash, not proof of free RAM or a safe install hook.'},
        'candidate_native_calls':{'heap_stats':'0x08036c38(total_u32*, free_u32*, minimum_u32*) -> bool; isolated ABI checked',
            'file_open':'0x08051c36; wrapper supplies volume, handle out, path, flags, source ID and line; full ABI/context unqualified',
            'file_close':'0x08051c48(handle); transitive SPIFFS flush/durability and blocking behavior unqualified',
            'file_write':'0x08051cce -> 0x08052934; durability, lock ordering, worst-case latency and write wear unqualified',
            'network_connect':'0x0808730c(socket, host, port); native proxy, not a standalone telemetry client',
            'network_callback':'0x0808734a(socket, callback); writes existing context callback; replacing it could disrupt the vendor backend'},
        'unmet_conditions':['Safe low-priority scheduled task hook and full calling convention.',
            'Fresh runtime heap/stack headroom; explicit RAM reservation and CPU budget.',
            'Native file flush/close durability, reserved capacity and wear budget.',
            'Socket ownership, callback multiplexing and reconnect lifecycle without disrupting vendor services.',
            'Authenticated client implementation with server pinning, bounded timeouts and boot/session identity.',
            'Reviewed matched patch/restore and stopped-state device qualification before mowing trials.'],
        'hardware_actions':'NONE; no Bluetooth, Wi-Fi, host configuration, image patch, upload, activation or movement.'}


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,required=True);args=parser.parse_args()
    if args.output.exists():raise FileExistsError('Preserve earlier research evidence')
    result=inspect();args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({'status':result['status'],'native_execution':result['native_execution'],'flash':result['flash'],'output':str(args.output)}))


if __name__=='__main__':main()
