"""Offline EPOS signal review using the Main dictionary, archive and a synthetic clock."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import struct
import sys
import tempfile

from check_wheel_sync import SAMPLE, ROOT, STACK, build
from inspect_bindings import load
sys.path.insert(0,str(ROOT.parent))
from check_station_161 import closed_logs, snapshots
from prepare_late_offer import TOOLS

FRAME=struct.Struct('<7I10B2x')
FIELDS=('stream','sequence','sample','local','gnss','correction','evidence',
        'receiving','used','stable','gps','rtk','ready','reliable','trusted','fx','in_confirmed')
UNKNOWN, NO_FEED, UNUSED, UNSTABLE, NO_3D, NOT_FIXED, LOCAL_LOSS, UNCONFIRMED, OLD_FIX, OLD_DATA, CONFLICT, BAD_STREAM=(
    1<<i for i in range(12))
INCONCLUSIVE, HELD, COHERENT, RECOVERED=range(4)
LIMIT=1000  # simulation only


def schema():
    _,model=load()
    types={r['name']:r for r in model['types']}
    for name,labels in [('tIGnssRtk_RtkSolution',['NO_FIX','FLOAT','FIX']),
                        ('tBoundarySupervisor_StateFX',['WAIT_FOR_RESET','NO_FIX','FLOAT_FIX',
                                                        'UNCONFIRMED_FIX','CONFIRMED_FIX'])]:
        values={int(r['value']):r['key'] for r in types[name]['enums']}
        assert set(values)==set(range(len(labels)))
        assert all(values[n].endswith('_'+s) for n,s in enumerate(labels))
    gps={int(r['value']):r['key'] for r in types['tIGnss_GPSFix']['enums']}
    assert set(gps)==set(range(6)) and gps[3]=='IGNSS_GPSFIX_3D_FIX'
    methods={r['family']+'.'+r['command']:r for r in model['methods']}
    public='IAUTHENTICAITON_LEVEL_NONE'
    for name,field in [('IsReceivingData','isReceivingData'),('IsDataUsed','isDataUsed'),
                       ('IsDataStreamStable','isDataStreamStable')]:
        method=methods['CorrectionDataManager.'+name]
        assert public in method['loginLevels']
        assert [(p['name'],p['type']) for p in method['outParams']]==[(field,'bool')]
    state=methods['SafetySupervisor.GetTrustedPositionStatus']
    assert public not in state['loginLevels']
    assert ('stateFX','tBoundarySupervisor_StateFX') in [(p['name'],p['type']) for p in state['outParams']]
    assert public not in methods['CorrectionDataManager.GetCorrectionDataAge']['loginLevels']
    lines={r['id']:r['text'] for r in model['logstrings']}
    assert 'Position trusted: %s, InFixConfirmedState: %s' in lines['BoundarySupervisorHirep.c:1321']
    assert lines['BoundarySupervisorHirep.c:1861'].startswith('FX-State: ')


def pack(row):
    return FRAME.pack(*(row.get(name,0 if j<7 else 255) for j,name in enumerate(FIELDS)))


def call(arm,rows,now,limit=LIMIT):
    assert len(rows) in (1,4)
    raw=b''.join(map(pack,rows))
    arm.mem_write(SAMPLE,raw)
    name='rml_epos_issues' if len(rows)==1 else 'rml_epos_window'
    result=arm.call(name,SAMPLE,now & 0xffffffff,limit,instructions=1024)
    assert bytes(arm.mem_read(SAMPLE,len(raw)))==raw
    return result


def archive(arm):
    folder=ROOT.parent/'private/restart-analysis-20261024'
    parents={p.parent for p in folder.glob('**/LogMultiFile__debug_1075*.log.txt')
             if 107520<=int(p.name.split('_')[-1].split('.')[0])<=107543}
    logs=closed_logs(parents)
    assert len(logs)==7019 and all(a[1]<b[1] and a[0]<=b[0] for a,b in zip(logs,logs[1:]))
    counts=Counter()
    transitions={}
    for t,i,module,line,v in logs:
        if module!='BoundarySupervisorHirep.c':
            continue
        if line=='1321':
            trusted,confirmed=map(int,v[1:3])
            counts[trusted,confirmed]+=1
            # A negative confirmation bit cannot identify which FX substate.
            issue=call(arm,[dict(trusted=trusted,in_confirmed=confirmed)],0)
            assert issue&UNKNOWN and not issue&NO_FEED
            assert bool(issue&UNCONFIRMED)==(not confirmed)
        elif line=='1861':
            old,new=map(int,v[1:3])
            transitions[i]=(old,new,round(t*1000))
            issue=call(arm,[dict(fx=new)],0)
            assert issue&UNKNOWN and bool(issue&UNCONFIRMED)==(new!=4)
    assert [(m,n) for _,i,m,n,_ in logs if i==75673]==[('BoundarySupervisorHirep.c','1182')]
    assert counts=={(0,0):63,(1,0):48,(1,1):14}
    assert [transitions[k][:2] for k in (75656,75662,75668,75674)]==[(3,0),(0,1),(1,2),(2,4)]
    assert transitions[75674][2]-transitions[75656][2]==6849
    # Public snapshots are sequential. Do not combine different rounds or
    # assign a correction age from the PC clock, RSSI or satellite count.
    records=ROOT.parents[1]/'app/private/diagnostics/station-161'
    captures=[json.loads(p.read_bytes()) for p in records.glob('native-*.json')]
    assert snapshots(captures)['fixed_rounds_with_161']==4
    results=[]
    for doc in sorted(captures,key=lambda d:d['started']):
        for j in sorted({q.get('round',0) for q in doc['queries']}):
            group={q['name']:q['values'] for q in doc['queries'] if q.get('round',0)==j and q['result']==0}
            assert not any(name.startswith('CorrectionDataManager.') for name in group)
            obs={}
            for field,key,sub in [('rtk','GnssRtk.GetRtkSolution','solution'),('gps','Gnss.GetGpsFix','gpsFix'),
                                  ('ready','LocalPosition.IsReady','isReady'),
                                  ('reliable','LocalPosition.IsReliable','isReliable')]:
                if key in group:
                    obs[field]=int(group[key][sub]['value'])
            issue=call(arm,[obs],0)
            assert issue&UNKNOWN and not issue&(NO_FEED|UNUSED|UNSTABLE|LOCAL_LOSS)
            results.append(bool(issue&NOT_FIXED))
    assert results==[True,False,False,False,False]
    return dict(trusted_unconfirmed=counts[1,0],last_reset_to_confirmation_ms=6849,
                native_rounds_without_correction_evidence=len(results))


def synthetic(arm):
    def series(start):
        rows=[]
        for i in range(4):
            tick=(start+500*i)&0xffffffff
            rows.append(dict(stream=17,sequence=i,sample=tick,local=(tick-30)&0xffffffff,
                gnss=(tick-45)&0xffffffff,correction=(tick-90)&0xffffffff,evidence=15,
                receiving=1,used=1,stable=1,gps=3,rtk=2,ready=1,reliable=1,trusted=1,fx=4))
        return rows
    for start in (10000,0xffffffff-700):
        rows=series(start)
        now=rows[-1]['sample']
        assert call(arm,rows,now)==COHERENT
        rows[0].update(evidence=7,receiving=0,used=0,stable=0,rtk=0,fx=1)
        assert call(arm,rows[:1],start)==NO_FEED|UNUSED|UNSTABLE|NOT_FIXED|UNCONFIRMED
        assert call(arm,rows,now)==RECOVERED
        assert call(arm,rows,now+206)==INCONCLUSIVE
        assert call(arm,rows,now,0)==INCONCLUSIVE
        def change(i,**kw):
            return [dict(r,**kw) if j==i else r for j,r in enumerate(rows)]
        for i in (1,2,3):
            for field in FIELDS[7:-1]:
                assert call(arm,change(i,**{field:255}),now)==INCONCLUSIVE
            assert call(arm,change(i,in_confirmed=1),now)==RECOVERED
            assert call(arm,change(i,in_confirmed=0),now)==INCONCLUSIVE
            assert call(arm,change(i,in_confirmed=2),now)==INCONCLUSIVE
            for bit in (1,2,4,8):
                assert call(arm,change(i,evidence=15^bit),now)==INCONCLUSIVE
            assert call(arm,change(i,fx=3),now)==HELD
            assert call(arm,change(i,stable=0),now)==HELD
            assert call(arm,change(i,stream=18),now)==INCONCLUSIVE
            assert call(arm,change(i,sequence=i-1),now)==INCONCLUSIVE
            assert call(arm,change(i,correction=rows[i-1]['correction']),now)==INCONCLUSIVE
            assert call(arm,change(i,local=rows[i-1]['local']),now)==INCONCLUSIVE
        for change_set,expected in [
                (dict(receiving=0),NO_FEED|CONFLICT),(dict(used=0),UNUSED|CONFLICT),
                (dict(gps=0),NO_3D|CONFLICT),(dict(reliable=0),LOCAL_LOSS|CONFLICT),
                (dict(fx=3),UNCONFIRMED),(dict(ready=0,reliable=0,fx=1,rtk=0),LOCAL_LOSS|NOT_FIXED|UNCONFIRMED),
                (dict(gnss=(now+1)&0xffffffff),OLD_FIX),
                (dict(local=(now-251)&0xffffffff),OLD_FIX),
                (dict(correction=(now-1001)&0xffffffff),OLD_DATA)]:
            altered=change(3,**change_set)
            assert call(arm,altered[-1:],now)==expected
            outcome=INCONCLUSIVE if expected&(CONFLICT|OLD_FIX|OLD_DATA) else HELD
            assert call(arm,altered,now)==outcome


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('Assertions required')
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--save',action='store_true')
    args=parser.parse_args()
    schema()
    private=ROOT.parent/'private/station-161'
    with tempfile.TemporaryDirectory(dir=private) as tmp:
        folder=Path(tmp)
        arm=build(folder,TOOLS,source='epos_review.c',entry='rml_epos_window')
        synthetic(arm)
        report=dict(synthetic=arm.calls,archive=archive(arm),stack_bytes=STACK-arm.stack_low,
                    text_bytes=len(arm.text),text_sha256=sha256(arm.text).hexdigest(),
                    hardware_contacted=False,installed=False)
        if args.save:
            target=private/'epos-review-01'
            target.mkdir(exist_ok=False)
            (target/'epos-review.elf').write_bytes((folder/'sync.elf').read_bytes())
            (target/'report.json').write_text(json.dumps(report,indent=2))
        print(json.dumps(report))
