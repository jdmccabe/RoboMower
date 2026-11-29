"""Prepare an unsigned native HTTP integration image. Offline, private outputs.

The complete matching7/23 restore is required before any installation. The older
5/23 restore cannot remove the new sector7 hooks and is NOT its recovery pair.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import struct
import sys
import prepare_collector_read_workers as workers
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'tools/firmware-analysis-deps'))
from capstone import Cs,CS_ARCH_ARM,CS_MODE_THUMB
from keystone import Ks,KS_ARCH_ARM,KS_MODE_THUMB,KS_MODE_LITTLE_ENDIAN
FLASH=0x08000000
BASELINE=ROOT.parent/'app/private/onboard/native-delivery-image.bin'
BASE_SHA='1ba82722d7534a691c034c39b50e4f2cc3e44383ccc849b3702bedff79de088c'
BRIDGE=ROOT/'private/native-delivery-20261121/bridge-build-06/delivery.bin'
BRIDGE_SHA='2e075c48d56fec37f397aa408550dae225f2f26e8137b1e5547b3ca64b0f7a23'
LOW,HIGH=0x081EC000,0x081EFD00
HOOKS=((0x0806F044,'rmlt_backend_connect',0x081EFD00),
       (0x08070718,'rmlt_backend_dispatch',0x081EFD20),
       (0x081F15EC,'rmlt_status_get',0x081EFD40),
       (0x081EA948,'rmlt_tick',None))
SECTORS=((7,0x60000),(23,0x1e0000))

def require(value,text):
    if not value:raise ValueError(text)

def artifact(build):
    build=Path(build);m=json.loads((build/'manifest.json').read_bytes());raw=(build/'delivery.bin').read_bytes()
    require(m['status']=='UNINSTALLED_NATIVE_HTTP_INTEGRATION_BUILD' and not m['encryption_added'] and
            m['flash']==LOW and m['limit']==HIGH and m['bytes']==len(raw) and
            sha256(raw).hexdigest()==m['sha256'] and 0<len(raw)<=HIGH-LOW,'Exact current integration build required.')
    for name,digest in m['source_sha256'].items():
        require(sha256((ROOT/'onboard_logger'/name).read_bytes()).hexdigest()==digest,'Source differs: '+name)
    require(not any(m['sections'].get(k,{}).get('bytes',0) for k in ('.bss','.data','.noinit')),'No writable static storage.')
    return raw,m

def branch(at,target):
    raw=bytes(Ks(KS_ARCH_ARM,KS_MODE_THUMB|KS_MODE_LITTLE_ENDIAN).asm(f'b.w {target:#x}',addr=at)[0])
    require(len(raw)==4,'Fixed wide branch required.');return raw

def candidate(before,build):
    require(len(before)==0x200000 and sha256(before).hexdigest()==BASE_SHA,'Exact accepted baseline required.')
    check=workers.isolated_builder().check_footer;check(before)
    bridge=BRIDGE.read_bytes();require(sha256(bridge).hexdigest()==BRIDGE_SHA and
        before[0x1f0800:0x1f0800+len(bridge)]==bridge,'Pinned shared source bridge differs.')
    raw,m=artifact(build);image=bytearray(before);allowed=set();patches=[]
    def put(at,data,erased=False):
        offset=at-FLASH;require(0<=offset and offset+len(data)<=len(image),'Patch outside image.')
        if erased:require(before[offset:offset+len(data)]==b'\xff'*len(data),'Reserved annex occupied.')
        image[offset:offset+len(data)]=data;allowed.update(range(offset,offset+len(data)))
    put(LOW,raw,True)
    decoder=Cs(CS_ARCH_ARM,CS_MODE_THUMB)
    caller=list(decoder.disasm(before[0x1ea70e:0x1ea712],0x081EA70E))
    require(len(caller)==1 and caller[0].mnemonic=='bl' and caller[0].op_str=='#0x81ea948',
            'Actual native maintenance caller must reach the fixed tick entry.')
    for at,name,trampoline in HOOKS:
        target=m['symbols'][name];require(LOW<=target<LOW+len(raw),'Hook target outside compiled code.')
        prefix=before[at-FLASH:at-FLASH+4]
        if trampoline is not None:
            instructions=list(decoder.disasm(prefix,at))
            require(instructions and sum(i.size for i in instructions)==4 and
                all(i.mnemonic in ('push','push.w','cmp','sub','sub.w','mov','movs') and
                    'pc' not in i.op_str for i in instructions),'Unrelocatable original entry prefix.')
            put(trampoline,prefix+branch(trampoline+4,at+4),True)
        put(at,branch(at,target))
        patches.append(dict(entry=hex(at),target=hex(target),name=name,original_prefix=prefix.hex(),
                            trampoline=hex(trampoline) if trampoline is not None else None))
    require(before[0x24eb4:0x24eb8]==struct.pack('<I',0x081f15ed),'Original public read dispatch differs.')
    length=struct.unpack_from('<I',before,0x1fff04)[0]
    require(0x20000+length>=0x1efd48,'Preserved image length does not cover new trampolines.')
    struct.pack_into('<I',image,0x1fff08,sum(image[0x20000:0x20000+length])&0xffffffff)
    struct.pack_into('<I',image,0x1fff0c,sum(image[0x1fff00:0x1fff0c]))
    allowed.update(range(0x1fff08,0x1fff10));check(image)
    differences=[i for i,(old,new) in enumerate(zip(before,image)) if old!=new]
    require(all(i in allowed for i in differences),'Patch escaped declared scope.')
    require(all(any(offset<=i<offset+0x20000 for _,offset in SECTORS) for i in differences),'Patch escaped sectors7/23.')
    require(before[0x1f0400:0x1f0440]==image[0x1f0400:0x1f0440],'Owner data profile changed.')
    return bytes(image),dict(status='UNSIGNED_NATIVE_HTTP_IMAGE_UNQUALIFIED',hardware_contacted=False,
        encryption_added=False,signed=False,installed=False,baseline_sha256=BASE_SHA,
        target_sha256=sha256(image).hexdigest(),build_sha256=m['sha256'],compiled_bytes=len(raw),
        changed_bytes=len(differences),sectors=[7,23],hooks=patches,
        limits='No matching7/23 install/restore workers, owner signatures, commissioned HTTP listener or live qualification yet. Never substitute the old5/23 restore.')

def prepare(output,build):
    output=Path(output).resolve();require(output.is_relative_to((ROOT/'private').resolve()),'Private output required.')
    before=BASELINE.read_bytes();image,m=candidate(before,build)
    output.mkdir(parents=True,exist_ok=False);(output/'expected-before.bin').write_bytes(before);(output/'target-full.bin').write_bytes(image)
    m['source_sha256']=sha256(Path(__file__).read_bytes()).hexdigest()
    (output/'manifest.json').write_bytes((json.dumps(m,indent=2)+'\n').encode('utf-8'));return m
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',required=True,type=Path);p.add_argument('--build',required=True,type=Path)
    a=p.parse_args();m=prepare(a.output,a.build);print(json.dumps({k:m[k] for k in ('status','target_sha256','compiled_bytes','sectors','limits')}))
