"""Offline interface audit and standalone charger evidence tests. No device access."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import struct
import tempfile

import check_charger_watch as watch
from check_arm import SAMPLE, STACK
from inspect_bindings import BASE, Cs, CS_ARCH_ARM, CS_MODE_THUMB, load

INPUT, PROXY, SOURCE, TIME, CONFLICT, ABSENT, PRESENT = range(7)
ENTRY = 'rml_charger_review'
EXTRA = struct.Struct('<5I')


def audit():
    image, model = load()
    pair = watch.assets()['diagnostic']
    for side in ('before','after'):
        for a,b in [(0x24538,0x24580),(0xb240e,0xb2a70),(0x19cb8e,0x19cc08)]:
            assert pair[side][a:b]==image[a:b]
    events = {(e['family'],e['name']):e for e in model['events']}
    assert not any(f in ('ChargerProxy','PatternActivityLeavingHiReP') for f,_ in events)
    status = events['Charger','Status']
    assert status['params']==[dict(name='status',type='uint32')]
    assert [int(p['value']) for p in status['protocol']]==[4486,4]
    assert {e['name'] for e in model['events'] if e['family']=='Charger' and
            any('time' in p['name'].lower() for p in e['params'])}=={'ChargerHarness'}
    stamp, = [a for a in model['attributes'] if (a['family'],a['name'])==('Charger','Timestamp')]
    assert stamp['get']=='Charger.GetChargingResistance'
    public = {m['command'] for m in model['methods'] if m['family']=='Charger' and
              'IAUTHENTICAITON_LEVEL_NONE' in m['loginLevels']}
    assert public=={'IsReady'}
    # Compare the SDK getter, successful reply and periodic event paths.
    # Read instructions and literal pools only. No callback registration.
    decoder=Cs(CS_ARCH_ARM,CS_MODE_THUMB)
    def op(addr):
        return next(decoder.disasm(image[addr-BASE:addr-BASE+4],addr))
    def literal(addr):
        ins=op(addr)
        assert ins.mnemonic.startswith('ldr') and '[pc, #' in ins.op_str
        delta=int(ins.op_str.split('#')[1][:-1],0)
        return struct.unpack_from('<I',image,((addr+4)&~3)+delta-BASE)[0]
    assert struct.unpack_from('<HHI',image,0x24568)==(4486,8,0x0819cbeb)
    assert op(0x0819cbf0).op_str=='#0x80b248c'
    base=literal(0x080b25a2)
    assert base==literal(0x080b2728)==literal(0x080b28ce)
    assert literal(0x080b248c)==base+12
    assert op(0x080b2490).op_str==op(0x080b27d2).op_str=='#0x803fece'
    assert op(0x080b25aa).op_str=='r0, r4, #0xc' and op(0x080b25ae).op_str=='#0x803ff9c'
    assert literal(0x080b27ca)==0xc30004 and op(0x080b27ce).op_str=='r0, r8, #0xc'
    assert op(0x080b27de).mnemonic=='blx'
    # Conditional defaults address the power flag but not the raw word.
    defaults=[int(i.op_str.split('#')[1],0) for i in decoder.disasm(image[0xb28ce:0xb2916],0x080b28ce)
              if i.mnemonic.startswith('add') and i.op_str.startswith('r0, r4, #')]
    assert defaults==[4,6,8,20,28,36,44] and literal(0x080b247c)==base+6
    return dict(public_charger_methods=sorted(public),status_event_has_time=False,
                timestamp_source=stamp['get'],verified_joint_observer=False)


def bound(arm):
    # Upper bound on instructions, counting both sides of IT conservatively.
    # Reject loops, unexpected branches, external calls and non-stack stores.
    ins={i.address:i for i in Cs(CS_ARCH_ARM,CS_MODE_THUMB).disasm(arm.text,0)}
    assert sum(i.size for i in ins.values())==len(arm.text)
    seen=set()
    lengths={}
    def longest(pc):
        if pc in lengths:
            return lengths[pc]
        assert pc not in seen
        seen.add(pc)
        i=ins[pc]
        name=i.mnemonic.split('.')[0]
        if name=='pop' and i.op_str.endswith('pc}'):
            length=1
        elif name in ('b','beq','bne','bhi','bls','blo','bhs','bmi','bpl','blt','ble','bgt','bge'):
            dest=int(i.op_str[1:],0)
            length=1+max(longest(dest),0 if name=='b' else longest(pc+i.size))
        else:
            assert name in ('mov','moveq','movne','cmp','push','ldr','and','ands','bic',
                            'lsls','sub','subs','movs','ite')
            length=1+longest(pc+i.size)
        lengths[pc]=length
        return length
    length=longest(0)
    assert len(seen)==len(ins) and length<100
    return length


def exercise(observer,review,limit):
    def stream(*events):
        observer.mem_write(watch.OUT,bytes(watch.FRAME.size))
        for t,kind,value in events:
            observer.call('rml_charger_note',watch.OUT,t&0xffffffff,kind,value,
                          writes=[(watch.OUT,watch.OUT+watch.FRAME.size)],instructions=160)
        return bytes(observer.mem_read(watch.OUT,watch.FRAME.size))

    def check(snapshot,want,*,power=1,word=1,source=110,now=130,budget=25,timed=1,coherent=1):
        # The 25 ms budget is an experimental fixture, never an installed limit.
        raw=snapshot+EXTRA.pack(coherent,timed,source&0xffffffff,word,power)
        review.mem_write(SAMPLE,raw)
        result=review.call(ENTRY,SAMPLE,SAMPLE+watch.FRAME.size,now&0xffffffff,budget,
                           instructions=limit+2)
        assert result==want,(want,result)
        assert bytes(review.mem_read(SAMPLE,len(raw)))==raw

    ready=(100,watch.READY,0)
    response=(115,watch.REPLY,1)
    lost=(116,watch.LOST,0)
    default=(117,watch.FALLBACK,0)
    report=(130,watch.REPORT,8)
    for physical_contact in (0,1):
        # Only the simulated ground truth supplies a known source time.
        # A power report never establishes mechanical contact.
        snapshot=stream(ready,(115,watch.REPLY,physical_contact))
        for flag in (0,1):
            for raw in (0,1):
                want=(PRESENT if physical_contact else ABSENT) if flag==raw==physical_contact else CONFLICT
                check(snapshot,want,power=flag,word=raw|0x100000)
        check(snapshot,SOURCE,power=physical_contact,word=physical_contact,timed=0)
        check(snapshot,SOURCE,power=physical_contact,word=physical_contact,coherent=0)
        check(snapshot,TIME,power=physical_contact,word=physical_contact,source=104)
        check(stream(ready,(115,watch.REPLY,physical_contact),lost,default,report),PROXY)
    # Matching caches with no observed successful reply are still unknown.
    check(stream(ready,(112,watch.CHANGE,1),report),PROXY)
    check(stream(ready,response,report),PRESENT,source=105)
    check(stream(ready,response,report),TIME,now=131)
    check(stream(ready,response,report),TIME,source=116)
    check(stream(ready,response),TIME,source=131)
    check(stream(ready,response),INPUT,budget=0)
    check(stream(ready,response),INPUT,power=2)
    check(stream(ready,response,(114,watch.LOST,0)),INPUT)
    check(stream(ready,(115,watch.REPLY,0),report),CONFLICT,power=0,word=0)
    # A queued old response received after readiness returns cannot renew evidence.
    restart=(118,watch.READY,0)
    previous=stream(ready,response,lost,default,restart,(120,watch.REPLY,1))
    check(previous,TIME,source=110)
    check(previous,PRESENT,source=119)
    check(stream(ready,response,default,(120,watch.REPLY,1)),TIME,source=116)
    check(stream((-20,watch.READY,0),(-2,watch.REPLY,1)),PRESENT,now=4,source=-5)
    assert review.call(ENTRY,0,0,0,0)==INPUT


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('Assertions required')
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--save',action='store_true')
    args=parser.parse_args()
    result=audit()
    with tempfile.TemporaryDirectory(dir=watch.candidate.OUTPUT.parent) as tmp:
        folder=Path(tmp)
        observer=watch.build(folder,watch.candidate.TOOLS,source='charger_watch.c',entry='rml_charger_note')
        assert sha256(observer.text).hexdigest()=='364bc7e4d1f5bf92e1a3c3f3204abc22044a9aaca1bfcd1fdc63a45cefa20743'
        review=watch.build(folder,watch.candidate.TOOLS,source='charger_review.c',entry=ENTRY)
        limit=bound(review)
        exercise(observer,review,limit)
        result.update(code_bytes=len(review.text),instructions_max=limit,stack_bytes=STACK-review.stack_low,
                      cases=review.calls,code_sha256=sha256(review.text).hexdigest(),
                      extra_input_bytes=EXTRA.size,hardware_contacted=False,installed=False)
        if args.save:
            target=watch.candidate.OUTPUT.parent/'charger-review-01'
            target.mkdir(exist_ok=False)
            (target/'charger-review.elf').write_bytes((folder/'sync.elf').read_bytes())
            (target/'report.json').write_text(json.dumps(result,indent=2))
        print(json.dumps(result))
