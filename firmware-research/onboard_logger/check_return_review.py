"""Offline return budget and hazard replay. No planner, radio or motion interface."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import struct
import tempfile
from hashlib import sha256
from check_wheel_sync import ROOT, SAMPLE, STACK, build

ROW = struct.Struct('<8I')
HOLD, ASSIST, WAIT, DUE, MONITOR, CHARGING = range(6)
UNCERTAIN, IDLE, SENT, CONTACT = range(4)
FULL = (1 << 14)-1


def decision(arm, rows, previous=IDLE, now=None):
    assert len(rows) == 5
    arm.mem_write(SAMPLE, b''.join(ROW.pack(*r) for r in rows))
    return arm.call('rml_return_review', SAMPLE, rows[-1][2] if now is None else now, previous)


def clear(available=200, cost=70, start=0):
    return [[1,i,(start+500*i) % 2**32,FULL,0,0,available,cost] for i in range(5)]


def synthetic(arm):
    baseline = clear()
    assert decision(arm, baseline) == DUE
    assert decision(arm, clear(start=2**32-1100)) == DUE
    assert decision(arm, baseline, now=2251) == HOLD
    assert decision(arm, baseline, now=1999) == HOLD
    assert decision(arm, baseline, UNCERTAIN) == HOLD
    assert decision(arm, baseline, 99) == HOLD
    assert decision(arm, baseline, CONTACT) == CHARGING
    for index in range(5):
        changes = [(0,2),(1,7),(2,123),(3,FULL+1),(5,1),(6,1001),(7,0),(7,2**32-1)]
        changes += [(3,FULL ^ (1<<n)) for n in range(14)]
        changes += [(4,code) for code in (10,14,15,78,161)]
        for field, value in changes:
            window = clear()
            window[index][field] = value
            for prior in (IDLE, SENT, CONTACT):
                assert decision(arm, window, prior) == HOLD, (index,field,value)
    for code, missing in [(15,4),(78,8)]:
        # A transient zero between two errors, followed by a quiet stream
        # without independent evidence, then five fully verified samples.
        history = []
        for i in range(20):
            flags = FULL if i >= 15 else FULL ^ missing
            fault = code if i in (3,5) else 0
            history.append([1,i,500*i,flags,fault,0,190,70])
            if i >= 4:
                assert decision(arm, history[-5:]) == (DUE if i == 19 else HOLD)
    # A separate mock accepts one intent. Include dispatch latency, travel
    # and docking consumption. No retry even on a rising battery estimate.
    for cost in (10,70,100,150,270,500):
        trigger = max(200,cost+100)
        phase, requests = IDLE, 0
        for available in (trigger+1,trigger,trigger,trigger+1):
            review = decision(arm, clear(available,cost), phase)
            if review == DUE:
                assert available == trigger and phase == IDLE
                phase, requests = SENT, requests+1
            else:
                assert review == (WAIT if phase == IDLE else MONITOR)
        assert requests == 1
        assert decision(arm, clear(cost+79,cost)) == ASSIST
        assert decision(arm, clear(50,cost)) == ASSIST
        remaining = trigger-20
        for spent in range(0,cost,10):
            assert decision(arm, clear(remaining-spent,cost-spent), SENT) == MONITOR
        assert remaining-cost >= 80
        assert decision(arm, clear(remaining-cost,cost), CONTACT) == CHARGING


def saved(arm, path):
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as db:
        (device,), = db.execute('SELECT device FROM collector_devices')
        for name,start,end,first,last in [
            ('slip','2026-12-14T04:35','2026-12-14T06:14',4126,5289),
            ('lift','2026-12-28T21:46','2026-12-28T21:47',6748,6766)]:
            observations = db.execute('''SELECT boot,reset,epoch,cycle,payload FROM collector_samples
                WHERE device=? AND received_at>=? AND received_at<? AND cycle BETWEEN ? AND ?
                ORDER BY cycle LIMIT 1165''',(device,start,end,first,last)).fetchall()
            assert len({r[:3] for r in observations}) == 1
            assert [r[3] for r in observations] == list(range(first,last+1))
            rows = []
            for _,_,_,cycle,payload in observations:
                item = json.loads(payload)
                assert item['complete'] is True and item['cycle'] == cycle
                r = item['readings']
                error = r['error']['value']
                if name == 'slip' and cycle <= 5283:
                    assert error == 78 and r['motion']['speed_mm_s'] == 0
                    assert r['trusted']['value'] == r['reliable']['value'] == 1
                # No authority, source time, route cost or traction evidence in a survey row.
                rows.append([1,cycle,item['ms_raw'],0,error,0,0,0])
            if name == 'lift':
                assert [r[4] for r in rows[4:7]] == [15,0,15]
            else:
                assert all(r[4] == 0 for r in rows[-6:])
            for i in range(len(rows)-4):
                assert decision(arm, rows[i:i+5]) == HOLD
            print(name, len(rows)-4, 'held windows')


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('Assertions required')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--toolchain', type=Path, required=True)
    parser.add_argument('--archive', type=Path)
    args = parser.parse_args()
    private = ROOT.parent/'private'
    with tempfile.TemporaryDirectory(dir=private if private.is_dir() else None) as tmp:
        arm = build(Path(tmp),args.toolchain.resolve(),source='return_review.c',entry='rml_return_review')
        synthetic(arm)
        print(dict(cases=arm.calls, code_bytes=len(arm.text), stack_bytes=STACK-arm.stack_low,
                   text_sha256=sha256(arm.text).hexdigest()))
        if args.archive:
            saved(arm,args.archive)
