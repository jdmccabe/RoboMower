"""Offline timing comparison. Raw captures stay private. Never authorizes motion."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sqlite3
from statistics import median

ROOT = Path(__file__).resolve().parent
DB = ROOT.parent / 'app/private/onboard/received.sqlite3'
NAME = re.compile(r'LogMultiFile__debug_(\d+)\.log\.txt')
VERSION = '40.16_Main-App-P21NA_112.3'


def require(ok, message):
    if not ok:
        raise ValueError(message)


def analyze(samples, logs):
    require(len(samples) >= 2 and len(logs) >= 2, 'Missing coverage')
    first = samples[0]
    intervals = []
    late = Counter()
    for a, b in zip(samples, samples[1:]):
        require(a['complete'] and b['complete'] and a['boot_identity'] == b['boot_identity']
                and b['cycle'] == a['cycle'] + 1 and b['ms_raw'] > a['ms_raw']
                and 0 <= b['st_raw'] - a['st_raw'] <= 10, 'Sample gap, restart or clock change')
        elapsed = b['ms_raw'] - a['ms_raw']
        intervals.append(elapsed)
        if elapsed > 2800:
            late[1 + a['cycle'] % 12] += 1
    require(2500 <= median(intervals) < 2800, 'Expected survey interval')
    require(all((s['readings']['maintenance']['flags'] & 3) == (3 if s['cycle'] % 12 == 0 else 0)
                for s in samples), 'Flush phase or receipt differs')
    # The mower log clock and st_raw share a clock. Neither is PC receipt time.
    start, end = first['st_raw'], samples[-1]['st_raw'] + 1
    require(logs[0][0] <= start and logs[-1][0] >= end, 'Closed logs do not bracket samples')
    require(all(a[0] <= b[0] and a[1] < b[1] for a,b in zip(logs, logs[1:])),
            'Log sequence changed, repeated or crossed a clock reset')
    window = [row for row in logs if start <= row[0] < end]
    require(window, 'No debug data in window')
    counts = Counter((m,n) for _,_,m,n,_ in window)
    gaps = [int(v[2])-int(v[3]) for _,_,m,n,v in window
            if (m,n)==('PositionFusion.c','564')]
    return dict(samples=len(samples), source_span_ms=samples[-1]['ms_raw']-first['ms_raw'],
                median_ms=median(intervals), maximum_ms=max(intervals), late_after_slot=dict(late),
                moving_samples=sum(s['readings']['motion']['speed_mm_s'] != 0 or
                                   s['readings']['blade']['measured_rpm'] != 0 for s in samples),
                errors=sorted({s['readings']['error']['value'] for s in samples}),
                debug_entries=len(window), can_overflows=counts['Can.c','445'],
                boundary_late=counts['BoundarySupervisorHirep.c','409'],
                charger_unready=counts['ChargerProxy.c','760'],
                unexpected_connections=counts['PatternActivityLeavingHiReP.c','1390'],
                fusion_warnings=len(gaps), longest_fusion_gap_ms=max(gaps,default=None))


def closed_logs(directories):
    paths = sorted((int(match[1]),p) for d in directories for p in d.glob('*.txt')
                   if (match := NAME.fullmatch(p.name)))
    require(paths and all(b[0]==a[0]+1 for a,b in zip(paths,paths[1:])), 'Need consecutive debug files')
    logs = []
    for _, path in paths:
        lines = path.read_text(errors='replace').splitlines()
        require(lines[0] == VERSION, 'Wrong log version')
        for line in lines[2:]:
            if not line.strip():
                continue
            t,i,_,m,n,v = line.split('/',5)
            logs.append((datetime.fromisoformat(t).replace(tzinfo=timezone.utc).timestamp(),
                         int(i),m,n,v.split('^')))
    return logs


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directories', nargs='+', type=Path)
    parser.add_argument('--since', required=True, help='First PC receipt ISO UTC, inclusive')
    parser.add_argument('--until', required=True, help='Last PC receipt ISO UTC, exclusive')
    args = parser.parse_args()
    with sqlite3.connect(DB.as_uri()+'?mode=ro',uri=True) as db:
        records = [json.loads(row[0]) for row in db.execute(
            'SELECT payload FROM collector_samples WHERE received_at>=? AND received_at<? ORDER BY cycle',
            (args.since,args.until))]
    print(json.dumps(analyze(records,closed_logs(args.directories)),indent=2))
