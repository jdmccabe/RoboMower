"""Offline Main 112.3 evidence and isolated RAM observer. No device I/O."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import struct
import sys
import tempfile

from check_wheel_sync import ROOT, STACK, build
from check_arm import OUT
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R4
from unicorn.arm_const import UC_ARM_REG_R5, UC_ARM_REG_R7, UC_ARM_REG_SP, UC_ARM_REG_PC
from inspect_bindings import NativeFixture, load, STACK as NATIVE_STACK, BASE, Cs, CS_ARCH_ARM, CS_MODE_THUMB

sys.path.insert(0,str(ROOT.parent))
from check_station_161 import closed_logs, timeline
from late_offer_pair import assets, candidate

FRAME = struct.Struct('<12I')
LOST, READY, CHANGE, REPLY, FALLBACK, REPORT, TRANSITION = range(1,8)
PROXY, UP, POWER, STATUS, INVALID, DEFAULT, CAPTURED, NEXT, BAD, STARTED = (1<<i for i in range(10))


def evidence():
    image,model = load()
    # Confirm the same code and literal pools in both pinned release images.
    item = assets()['diagnostic']
    for start,end in [(0x24538,0x24580),(0x28d2c,0x28d38),(0x885a4,0x885f8),
                      (0xb240e,0xb2a70),(0xcbe18,0xcd730),(0x19cb8e,0x19cc08),
                      (0x1ad0de,0x1ad0ea),(0x3fd98,0x3ffa0)]:
        assert item['before'][start:end]==image[start:end]==item['after'][start:end]
    methods = {(r['family'],r['command']):r for r in model['methods']}
    for name,cmd,kind in [('GetStatus',8,'uint32'),('IsChargingPowerConnected',4,'bool')]:
        row = methods['Charger',name]
        assert [int(p['value']) for p in row['protocol']]==[4486,cmd]
        assert [p['type'] for p in row['outParams']]==[kind]
    states, = [r['enums'] for r in model['types'] if r['name']=='tPatternActivityLeavingHiReP_State']
    names = {int(s['value']):s['key'] for s in states}
    assert set(names)==set(range(20)) and names[8].endswith('_MOVE_TO') and names[2].endswith('_PREPARE_UNDOCKING')
    assert struct.unpack_from('<HHI',image,0x24538)==(4486,4,0x0819cb8f)
    assert struct.unpack_from('<HHI',image,0x28d2c)==(6110,0,0x081ad0df)
    decoder=Cs(CS_ARCH_ARM,CS_MODE_THUMB)
    for at,dest in [(0x0819cb94,0x080b2470),(0x081ad0e4,0x080cbe18),
                    (0x080b2880,0x080b259c),(0x080b2632,0x0803ff54),
                    (0x080b28dc,0x0803ff54),(0x080885bc,0x080b2470),
                    (0x080cc7ce,0x080cbe6c)]:
        ins=next(decoder.disasm(image[at-BASE:at-BASE+4],at))
        assert ins.mnemonic in ('b','bl') and ins.op_str==f'#{dest:#x}'

    # Run bounded, unchanged instruction slices. Stop before log, state
    # change, SafeBool store, dispatch and all external task calls.
    def fragment(start,end,regs=(),state=8,reply=None):
        c=NativeFixture(image).cpu
        c.reg_write(UC_ARM_REG_SP,NATIVE_STACK-32)
        c.mem_write(0x20043230,bytes([state]))
        if reply is not None:
            c.reg_write(UC_ARM_REG_R1,0x20010000)
            c.mem_write(0x20010000,struct.pack('<IHHIII',0,4486,8,reply,0x20010010,1))
        for reg,v in regs:
            c.reg_write(reg,v)
        c.emu_start(start|1,end,count=32,timeout=100000)
        assert c.reg_read(UC_ARM_REG_PC)==end
        return c

    # The non-simulated getter and the conditional proxy-loss default
    # address the same cached PowerConnected SafeBool. This does not
    # establish whether the conditional branch executed on the trip.
    cell=fragment(0x080b247c,0x080b2480).reg_read(UC_ARM_REG_R0)
    base=fragment(0x080b28ce,0x080b28d0).reg_read(UC_ARM_REG_R4)
    default=fragment(0x080b28d8,0x080b28dc,[(UC_ARM_REG_R4,base)])
    assert default.reg_read(UC_ARM_REG_R0)==cell==0x20007332 and default.reg_read(UC_ARM_REG_R1)==1
    assert fragment(0x080b2848,0x080b2880,reply=0).reg_read(UC_ARM_REG_R0)==1
    fragment(0x080b2848,0x080b286c,reply=256)  # failure goes to logging, not status input
    for word in (0,1,0x100000,0xffffffff):
        bit=fragment(0x080b25bc,0x080b25c0,[(UC_ARM_REG_R7,word)]).reg_read(UC_ARM_REG_R5)
        assert bit==word & 1
        update=fragment(0x080b262e,0x080b2632,[(UC_ARM_REG_R4,base),(UC_ARM_REG_R5,bit)])
        assert update.reg_read(UC_ARM_REG_R0)==cell and update.reg_read(UC_ARM_REG_R1)==bit
    for value in (0,1):
        # Conditional selection after the bridge has obtained a boolean.
        msg=fragment(0x080885c0,0x080885d6,[(UC_ARM_REG_R0,value)]).reg_read(UC_ARM_REG_R1)
        assert msg==(0x029e0002 if value else 0x029e0003)
        c=fragment(0x080cc798,0x080cc7c8 if value else 0x080cc7d2,[(UC_ARM_REG_R0,msg)])
        if value:
            assert c.reg_read(UC_ARM_REG_R2)==1390
            source=b'PatternActivityLeavingHiReP.c'
            assert bytes(c.mem_read(c.reg_read(UC_ARM_REG_R1),len(source)))==source
            assert struct.unpack('<I',bytes(c.mem_read(NATIVE_STACK-32,4)))==(8,)
            assert fragment(0x080cc7cc,0x080cc7ce).reg_read(UC_ARM_REG_R0)==2
            fragment(0x080cc798,0x080cc7d2,[(UC_ARM_REG_R0,msg)],state=2)


def replay(arm):
    archive=ROOT.parent/'private/restart-analysis-20261024'
    dirs={p.parent for p in archive.glob('**/LogMultiFile__debug_1075*.log.txt')
          if 107520<=int(p.name.split('_')[-1].split('.')[0])<=107543}
    logs=closed_logs(dirs)
    reference=timeline(logs)
    origin=next(round(t*1000) for t,i,*_ in logs if i==75000)
    def reset():
        arm.mem_write(OUT,bytes(FRAME.size))
    def note(ms,event,value=0):
        arm.call('rml_charger_note',OUT,ms & 0xffffffff,event,value,
                 writes=[(OUT,OUT+FRAME.size)],instructions=160)
        return FRAME.unpack(bytes(arm.mem_read(OUT,FRAME.size)))

    # The log has power *edges*, not every input. No reply or fallback
    # observation is synthesized for the archive. Preserve order on ties.
    reset()
    for t,i,module,line,v in logs:
        if not 74451<=i<=75032:
            continue
        ms=round(t*1000)-origin+70000
        if module=='ChargerProxy.c' and line in ('760','768','490'):
            row=note(ms,{'760':LOST,'768':READY,'490':CHANGE}[line],int(v[2]) if line=='490' else 0)
        elif module=='PatternActivityLeavingHiReP.c' and line in ('993','1390'):
            row=note(ms,REPORT,int(v[1])) if line=='1390' else note(ms,TRANSITION,int(v[1])*256+int(v[2]))
        else:
            continue
        if i in (74608,74825):
            assert not row[0] & CAPTURED
        if i==75014:
            assert row[0]==STARTED|PROXY|POWER|INVALID|CAPTURED
            assert row[2]==reference['unexpected_after_unready_ms']==9
            assert (row[3],row[5])==(30789,0) and row[8:10]==(70021,8)
        if i==75015:
            saved=row
        if i==75021:
            assert ms-saved[8]==reference['transition_before_power_fall_ms']==18
    assert row==saved and row[10:]==(2,0) and row[0] & NEXT
    assert not row[0] & (STATUS|DEFAULT|UP|BAD)

    # Controlled counterfactuals. These inputs are absent from the archive.
    reset()
    assert note(21,REPORT,8)[0]==STARTED|CAPTURED
    for offset in (0,0xfffffff0):
        reset()
        note(offset,READY)
        note(offset+1,REPLY,0x100000)
        note(offset+12,LOST)
        note(offset+13,FALLBACK)
        note(offset+15,LOST)
        x=note(offset+21,REPORT,8)
        assert x[0]==STARTED|PROXY|STATUS|DEFAULT|INVALID|CAPTURED
        assert (x[2],x[4],x[6],x[7])==(9,20,0,8)
        assert note(offset+20,TRANSITION,0x802)[0] & BAD
    reset()
    note(0,READY)
    note(1,REPLY,1)
    note(2,LOST)
    note(3,READY)
    assert note(4,REPORT,8)[0] & INVALID
    reset()
    note(1,READY)
    note(2,REPLY,1)
    x=note(3,REPORT,8)
    assert x[0]==STARTED|PROXY|UP|STATUS|CAPTURED and x[4]==1 and x[6]==1
    assert note(4,TRANSITION,0x302)[0] & BAD
    reset()
    note(1,READY)
    note(2,REPLY,0)
    note(4,FALLBACK)
    x=note(7,REPORT,8)
    assert x[0]==STARTED|PROXY|UP|STATUS|DEFAULT|INVALID|CAPTURED
    assert (x[4],x[6],x[7])==(5,0,3)
    assert note(8,REPLY,1)[2:]==x[2:]
    return dict(proxy_unready_ms=saved[2],previous_power_edge_ms=saved[3],
                reply_age_ms=None,physical_contact=None,fallback_observed=None,
                leaving=[saved[9],saved[10]],transition_delay_ms=saved[11])


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('Assertions required')
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--save',action='store_true',help='Keep a new private standalone ELF and report')
    args=parser.parse_args()
    evidence()
    with tempfile.TemporaryDirectory(dir=candidate.OUTPUT) as tmp:
        folder=Path(tmp)
        arm=build(folder,candidate.TOOLS,source='charger_watch.c',entry='rml_charger_note')
        report=dict(replay=replay(arm),code_bytes=len(arm.text),stack_bytes=STACK-arm.stack_low,
                    state_bytes=FRAME.size,code_sha256=sha256(arm.text).hexdigest(),
                    sources={p:sha256((ROOT/p).read_bytes()).hexdigest()
                             for p in ('charger_watch.h','charger_watch.c','check_charger_watch.py')},
                    integrated=False,hardware_contacted=False)
        if args.save:
            target=candidate.OUTPUT.parent/'charger-watch-01'
            target.mkdir(exist_ok=False)
            (target/'charger-watch.elf').write_bytes((folder/'sync.elf').read_bytes())
            (target/'report.json').write_text(json.dumps(report,indent=2))
        print(json.dumps(report))
