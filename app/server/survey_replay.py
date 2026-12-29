"""Offline dead reckoning checks on saved travel samples.

This measures agreement between mower outputs, never independent ground truth.
No access to the live app, no map writes and no prediction used for control.
"""
import argparse
from contextlib import closing
from datetime import datetime, timezone
from itertools import pairwise
import json
from math import cos, hypot, radians, sin
from pathlib import Path
import sqlite3
from statistics import median

from .terrain import angle_delta, DIRECTION_HEADING_LIMIT_DEG
from .wheel_sync import integer


def qualified(sample):
    if sample.get('complete') is not True:
        return False
    r = sample['readings']
    p = r['position']
    return (all(r[k]['value'] == 1 for k in ('ready', 'trusted', 'reliable', 'sensor_ok'))
            and r['error']['value'] == 0 and r['activity']['value'] == 2
            and r['state']['value'] == 6 and r['blade']['measured_rpm'] == 0
            and integer(p['accuracy_xy_mm'], 1, 100)
            and integer(p['accuracy_heading_tenths'], 1, 10*DIRECTION_HEADING_LIMIT_DEG)
            and integer(p['heading_tenths'], -3600, 3600)
            and integer(r['orientation']['yaw_tenths'], -3600, 3600)
            and integer(r['motion']['speed_mm_s'], -1500, 1500))


def predict(heading_deg, turn_deg, start_speed, end_speed, dt_ms):
    """Signed trapezoid speed and midpoint heading in local east/north axes."""
    distance = (start_speed + end_speed)*dt_ms/2000
    direction = radians(heading_deg + turn_deg/2)
    return distance*cos(direction), distance*sin(direction)


def windows(rows, steps=1):
    """Mask intermediate positions and headings. Use only quality flags to split runs."""
    # The DB key distinguishes clock restarts and duplicate cycle numbers.
    count = 0
    for (key, a), (other, b) in pairwise(rows):
        if (key != other or not qualified(a) or not qualified(b)
                or b['cycle'] != a['cycle'] + 1):
            count = 0
            continue
        dt = b['ms_raw'] - a['ms_raw']
        r, s = a['readings'], b['readings']
        if not 2200 <= dt <= 3000 or not r.get('origin') or r['origin'] != s.get('origin'):
            count = 0
            continue
        if not count:
            anchor = r['position']
            h = anchor['heading_tenths']/10
            east = north = rotation = elapsed = 0
        v, w = r['motion']['speed_mm_s'], s['motion']['speed_mm_s']
        yaw = angle_delta(s['orientation']['yaw_tenths']/10, r['orientation']['yaw_tenths']/10)
        dx, dy = predict(h + rotation, yaw, v, w, dt)
        east += dx
        north += dy
        rotation += yaw
        elapsed += dt
        count += 1
        if count < steps:
            continue
        count = 0
        # Never select straight intervals on observed displacement or end heading.
        straight = steps == 1 and abs(yaw) <= 5 and min(abs(v), abs(w)) >= 180 and abs(v-w) <= 40
        q = s['position']
        x, y = q['x_mm']-anchor['x_mm'], q['y_mm']-anchor['y_mm']
        turn = angle_delta(q['heading_tenths']/10, h)
        yield dict(ms=elapsed, yaw=rotation, turn=turn, straight=straight,
                   position_error_mm=hypot(east-x, north-y), hold_error_mm=hypot(x, y))


def metrics(pairs):
    errors = [p['position_error_mm'] for p in pairs]
    residuals = [abs(angle_delta(p['yaw'], p['turn'])) for p in pairs]
    return dict(count=len(pairs),
                median_ms=median(p['ms'] for p in pairs) if pairs else None,
                median_turn_error_deg=round(median(residuals), 2) if pairs else None,
                max_turn_error_deg=round(max(residuals), 2) if pairs else None,
                median_error_mm=round(median(errors)) if errors else None,
                max_error_mm=round(max(errors)) if errors else None,
                median_hold_mm=round(median(p['hold_error_mm'] for p in pairs)) if pairs else None,
                better_than_hold=sum(p['position_error_mm'] < p['hold_error_mm'] for p in pairs))


def summarize(rows):
    pairs = list(windows(rows))
    turns = [p for p in pairs if 10 <= abs(p['turn']) <= 100]
    return dict(single=metrics(pairs), turns=metrics(turns),
                same_sign=sum(p['yaw']*p['turn'] > 0 for p in turns),
                straight=metrics([p for p in pairs if p['straight']]),
                motion_qualified=False)


def saved(db, start, end):
    if db.execute('SELECT count(DISTINCT device) FROM collector_samples').fetchone()[0] != 1:
        raise ValueError('Select a single mower database')
    for device, boot, reset, epoch, cycle, payload in db.execute(
            'SELECT device,boot,reset,epoch,cycle,payload FROM collector_samples '
            'WHERE received_at>=? AND received_at<? ORDER BY device,boot,reset,epoch,cycle',
            (start, end)):
        sample = json.loads(payload)
        if sample['boot_identity'] != [boot, reset] or sample['cycle'] != cycle:
            raise ValueError('Sample identity mismatch')
        yield (device, boot, reset, epoch), sample


def utc(value):
    stamp = datetime.fromisoformat(value)
    if stamp.tzinfo is None:
        raise ValueError('Time zone required')
    return stamp.astimezone(timezone.utc).isoformat(timespec='microseconds')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('from_receipt', type=utc)
    parser.add_argument('until_receipt', type=utc)
    args = parser.parse_args()
    if args.from_receipt >= args.until_receipt:
        parser.error('Expected increasing receipt times')
    path = Path(__file__).resolve().parents[1]/'private/onboard/received.sqlite3'
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro', uri=True)) as db:
        db.execute('BEGIN')
        report = summarize(saved(db, args.from_receipt, args.until_receipt))
        report['four_steps'] = metrics(list(windows(saved(db, args.from_receipt, args.until_receipt), 4)))
        print(json.dumps(report))
