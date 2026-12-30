"""Run the standalone Cortex-M4 synchronizer on synthetic asynchronous inputs."""
import argparse
import json
import math
from pathlib import Path
import struct
import tempfile

from build_native_delivery import run,ROOT
from check_arm import ArmCore,FLASH,SAMPLE,OUT,STACK

FRAME=struct.Struct('<6I3hH')
RESULT=struct.Struct('<3I3hH')


def build(folder,tools,*,source='wheel_sync.c',entry='rml_align_motion'):
    def tool(n):
        return tools/('arm-none-eabi-'+n+('.exe' if (tools/'arm-none-eabi-gcc.exe').exists() else ''))
    elf=folder/'sync.elf'
    run([tool('gcc'),'-std=c11','-Os','-mcpu=cortex-m4','-mthumb','-mfloat-abi=soft',
         '-Wall','-Wextra','-Wconversion','-Wshadow','-Werror','-ffreestanding','-nostdlib',
         f'-Wl,-Ttext={FLASH:#x},-e,{entry}',source,'-o',elf])
    run([tool('objcopy'),'-O','binary','--only-section=.text',elf,folder/'core-flash.bin'])
    symbols={name:int(addr,16) for row in run([tool('nm'),'--defined-only',elf]).splitlines()
             if len(row.split())==3 for addr,kind,name in [row.split()] if kind=='T'}
    (folder/'symbols.json').write_text(json.dumps(symbols))
    return ArmCore(folder)


def trial(arm):
    def call(rows,expected=0):
        arm.mem_write(SAMPLE,b''.join(FRAME.pack(*row) for row in rows))
        sentinel=b'Z'*RESULT.size
        arm.mem_write(OUT,sentinel)
        rc=arm.call('rml_align_motion',SAMPLE,OUT,writes=[(OUT,OUT+RESULT.size)])
        assert rc==expected,(rc,expected)
        raw=bytes(arm.mem_read(OUT,RESULT.size))
        if rc:
            assert raw==sentinel
        else:
            return RESULT.unpack(raw)

    def frames(start,dl,dr):
        # Exact signed linear ramps. Each wheel is observed independently.
        def tick(t):return (start+t)%2**32
        return [[1,i,tick(t),tick(t+dl),tick(t+dr),7,900+i,2*(t+dl)-500,
                 400-3*(t+dr),tick(t)%65536] for i,t in enumerate((0,100,200))]

    for start in (500,65500,2**32-85):
        for dl in (-25,-10,0,11,25):
            for dr in (-25,-5,0,17,25):
                result=call(frames(start,dl,dr))
                assert result==(1,1,(start+100)%2**32,901,-300,100,100 if dl or dr else 0),(start,dl,dr,result)
    for field,value,expected in [(0,2,2),(1,3,2),(2,500,3),(3,626,4),(4,574,4),
        (5,6,1),(5,3,1),(6,3601,1),(7,1501,1),(8,-1501,1),(9,608,4),(9,500,3)]:
        rows=frames(500,10,-10)
        rows[1][field]=value
        call(rows,expected)
    # A changing differential turn sampled on either side of the IMU,
    # including reverse wheel motion. Compare predicted yaw rate against
    # simultaneous ground truth, never against a wheel-derived position.
    def velocity(t):
        return (round(80+260*math.sin(t/500)),round(60-220*math.sin(t/380)))
    frames=[]
    raw_errors=[]
    aligned_errors=[]
    for i in range(103):
        ms=64000+100*i
        left=ms-20
        right=ms+18
        frames.append([1,i,ms,left,right,7,round(100*math.cos(ms/1000)),
                       velocity(left)[0],velocity(right)[1],ms%65536])
        if len(frames)<3:continue
        result=call(frames[-3:])
        assert result[:4]==(1,i-1,ms-100,frames[-2][6])
        l,r=velocity(ms-100)
        for errors,(x,y) in [(raw_errors,frames[-2][7:9]),(aligned_errors,result[4:6])]:
            errors.append(abs(math.degrees(((x-y)-(l-r))/400)))
    raw=sum(raw_errors)/len(raw_errors)
    aligned=sum(aligned_errors)/len(aligned_errors)
    assert aligned<raw and max(aligned_errors)<1
    print(dict(arm_cases=arm.calls,code_bytes=len(arm.text),stack_bytes=STACK-arm.stack_low,
               mean_raw_error_deg_s=round(raw,3),mean_aligned_error_deg_s=round(aligned,3),
               hardware_contacted=False,motion_qualified=False))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--toolchain',required=True,type=Path)
    args=parser.parse_args()
    with tempfile.TemporaryDirectory(dir=ROOT.parent/'private') as tmp:
        trial(build(Path(tmp),args.toolchain.resolve()))
