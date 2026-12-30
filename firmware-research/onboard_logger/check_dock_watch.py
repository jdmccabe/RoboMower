"""Offline battery escalation. No device, network, or firmware image writes."""
import argparse
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import struct
import sys
import tempfile

from check_arm import OUT
from check_return_review import HOLD, ASSIST, DUE, MONITOR, CHARGING, SENT, clear, decision
from check_wheel_sync import ROOT, SAMPLE, STACK, build
from inspect_bindings import load
sys.path.insert(0, str(ROOT.parent))
from prepare_late_offer import TOOLS

REPORT = struct.Struct('<3I6B2x')
STATE = struct.Struct('<5I')
NONE, WATCH, HELP, URGENT, CRITICAL = range(5)
UNKNOWN, CONFIRMED = 16, 32


def schema():
    _, model = load()
    level, = [t for t in model['types'] if t['name'] == 'tIBattery_Level']
    assert level['type'] == 'uint8' and level['range'] == dict(start=0, stop=100)
    methods = {m['family']+'.'+m['command']: m for m in model['methods']}
    for name, ids, field in [
            ('Battery.GetBatteryLevel', [4106,20], 'tIBattery_Level'),
            ('Battery.IsCharging', [4106,21], 'bool'),
            ('Battery.IsChargingRaw', [4106,24], 'bool'),
            ('ChargingStation.GetMowerInCS', [4692,27], 'bool')]:
        m = methods[name]
        assert 'IAUTHENTICAITON_LEVEL_NONE' in m['loginLevels']
        assert [int(p['value']) for p in m['protocol']] == ids
        assert [p['type'] for p in m['outParams']] == [field]


def reset(arm):
    arm.mem_write(OUT, bytes(STATE.size))


def observe(arm, percent, review=HOLD, *, stream=1, seq=1, tick=None,
            age=0, contact=0, charging=0, raw=0, synced=1, searching=0):
    if tick is None:
        tick = seq*500
    record = REPORT.pack(stream, seq, tick & 0xffffffff, percent, contact,
                         charging, raw, synced, searching)
    arm.mem_write(SAMPLE, record)
    result = arm.call('rml_dock_watch', OUT, SAMPLE, (tick+age) & 0xffffffff, review,
                      writes=[(OUT, OUT+STATE.size)], instructions=300)
    assert bytes(arm.mem_read(SAMPLE, REPORT.size)) == record
    assert STATE.unpack(arm.mem_read(OUT, STATE.size))[-1] == result & 15
    return result


def synthetic(arm, rr):
    # Evaluate the real isolated return policy, leaving its decision untouched.
    for bit in range(14):
        window = clear(170)
        window[-1][3] ^= 1 << bit
        review = decision(rr, window, SENT)
        reset(arm)
        assert review == HOLD and observe(arm, 17, review) == HELP
    window = clear(170)
    window[-1][5] = 1
    assert decision(rr, window) == HOLD
    due, monitor = decision(rr, clear(170)), decision(rr, clear(170), SENT)
    assist = decision(rr, clear(350, 300))
    assert (due, monitor, assist) == (DUE, MONITOR, ASSIST)
    reset(arm)
    assert observe(arm, 35, assist) == HELP
    reset(arm)
    assert observe(arm, 21) == NONE
    assert observe(arm, 20, due, seq=2) == WATCH
    assert observe(arm, 17, monitor, seq=3) == WATCH
    assert observe(arm, 17, monitor, seq=4, searching=1) == HELP
    assert observe(arm, 10, monitor, seq=5) == URGENT
    assert observe(arm, 5, monitor, seq=6) == CRITICAL
    assert observe(arm, 55, CHARGING, seq=7) == CRITICAL | UNKNOWN
    # STOP can keep HOLD active even while the charging indications agree.
    good = dict(contact=1, charging=1, raw=1)
    for change in [dict(raw=0), dict(charging=0), dict(contact=0), dict(raw=255),
                   dict(percent=101), dict(synced=0), dict(stream=0), dict(stream=2),
                   dict(seq=3), dict(seq=2), dict(seq=5), dict(age=251), dict(age=-1),
                   dict(tick=1899), dict(tick=2251), dict(tick=1500), dict(searching=1),
                   dict(review=ASSIST), dict(review=255)]:
        reset(arm)
        assert observe(arm, 2) == CRITICAL
        for i in (2,3):
            assert observe(arm, 6, seq=i, **good) == CRITICAL | UNKNOWN
        row = dict(percent=7, seq=4, **good)
        row.update(change)
        assert observe(arm, **row) == CRITICAL | UNKNOWN, change
        assert observe(arm, 8, seq=5, **good) == CRITICAL | UNKNOWN, change
    for start in (0, 2**32-600):
        reset(arm)
        assert observe(arm, 5, seq=0, tick=start) == CRITICAL
        for n in (1,2,3,4):
            result = observe(arm, 6, seq=n, tick=start+500*n, age=250, **good)
            assert result == (CONFIRMED if n >= 3 else CRITICAL | UNKNOWN)
        assert observe(arm, 6, seq=5, tick=start+2500) == URGENT
    reset(arm)
    assert observe(arm, 255, synced=0) == UNKNOWN
    assert observe(arm, 4, synced=0) == CRITICAL | UNKNOWN
    # A fresh higher percentage cannot make the old unverified low current.
    assert observe(arm, 48, contact=1) == CRITICAL | UNKNOWN
    assert observe(arm, 4, seq=2) == CRITICAL
    assert arm.call('rml_dock_watch', OUT, 0, 0, HOLD,
                    writes=[(OUT, OUT+STATE.size)], instructions=300) == CRITICAL | UNKNOWN


def replay(arm, path):
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro', uri=True)) as db:
        rows = [json.loads(p) for p, in db.execute("""
            SELECT payload FROM activity_events WHERE source='cloud'
            AND observed_at>='2026-12-28T15:45' AND observed_at<'2026-12-28T21:47'
            ORDER BY observed_at, id""")]
    events = [r for r in rows if r['kind']=='activity' and 'recovery_context' in r['data']]
    assert len({r['mower_id'] for r in events}) == 1
    # Two distinct observed trips. Never infer charging or a discharge rate
    # from activity changes, and never map a cloud receipt to a source tick.
    output = []
    for start, end in [('15:45','16:59'), ('21:38','21:47')]:
        reset(arm)
        for event in events:
            time = event['observed_at'][11:19]
            if not start <= time < end:
                continue
            data = event['data']
            status = data['current']
            percent = data['recovery_context']['battery_percent']
            result = observe(arm, percent, stream=0, seq=0, synced=0,
                             contact=255, charging=255, raw=255, searching=255)
            assert result & UNKNOWN and not result & CONFIRMED
            output.append((time, status['state'], status['activity'], percent, result & 15))
    assert len(output) == 20
    assert ('15:50:18','IN_OPERATION','GOING_HOME',17,HELP) in output
    assert ('16:28:55','STOPPED','NOT_APPLICABLE',7,URGENT) in output
    assert ('16:35:01','IN_OPERATION','NOT_APPLICABLE',5,CRITICAL) in output
    assert ('16:58:32','IN_OPERATION','PARKED_IN_CS',48,CRITICAL) in output
    assert ('21:39:30','IN_OPERATION','GOING_HOME',5,CRITICAL) in output
    assert output[-1] == ('21:46:14','IN_OPERATION','PARKED_IN_CS',2,CRITICAL)
    return len(output)


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('Assertions required')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--save', action='store_true')
    args = parser.parse_args()
    schema()
    private = ROOT.parent/'private/station-161'
    with tempfile.TemporaryDirectory(dir=private) as tmp:
        folder = Path(tmp)
        rr = build(folder, TOOLS, source='return_review.c', entry='rml_return_review')
        arm = build(folder, TOOLS, source='dock_watch.c', entry='rml_dock_watch')
        synthetic(arm, rr)
        count = replay(arm, ROOT.parents[1]/'app/private/observations.sqlite3')
        result = dict(archive_events=count, code_bytes=len(arm.text), stack_bytes=STACK-arm.stack_low,
                      calls=arm.calls, text_sha256=sha256(arm.text).hexdigest(),
                      sources={f:sha256((ROOT/f).read_bytes()).hexdigest() for f in
                               ('dock_watch.c','return_review.c','return_review.h','check_dock_watch.py')})
        if args.save:
            target = private/'dock-watch-01'
            target.mkdir(exist_ok=False)
            (target/'dock-watch.elf').write_bytes((folder/'sync.elf').read_bytes())
            (target/'report.json').write_text(json.dumps(result, indent=2))
        print(result)
