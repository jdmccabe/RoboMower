"""Fixed read-only wheel study. No calibration, commands or cutting credit."""
import math
from datetime import datetime
from statistics import median

FORMAT = 'robomower-wheel-study-v1'
MAX_SAMPLES = 60
SECONDS = 30
KEYS = ('ready_before','reliable_before','pose_before','wheel_left_speed',
        'wheel_right_speed','driver_speed','pose_after','reliable_after','ready_after',
        'wheel_left_rotation','wheel_right_rotation','orientation','slope','sensor_ok',
        'blade_rpm','mower_state','mower_activity')


def profile(schema):
    by_key = {s['key']: s for s in schema['sample']}
    return [by_key[k] for k in KEYS]


def milliseconds(new, old):
    return (datetime.fromisoformat(new)-datetime.fromisoformat(old)).total_seconds()*1000


def summarize(samples):
    """Screen for sustained wheel motion with little translation AND little yaw.

    A stationary center during a successful pivot is expected. Even a positive
    result is a review candidate only. Sequential getter replies cannot prove
    slip or distinguish lost traction from contact with tall grass.
    """
    periods, skews, streak, candidates = [], [], [], []
    moving = paired = qualified = 0
    previous = None
    for index,s in enumerate(samples):
        reads, motion, pose = s['read_windows'],s['motion'],s['position']
        t = reads['pose_before']['observed_at']
        dt = milliseconds(t,previous) if previous else None
        previous = t
        if dt is not None:
            periods.append(dt)
        left,right = motion['left_mm_s'],motion['right_mm_s']
        if left is None or right is None:
            streak.clear()
            continue
        paired += 1
        span = milliseconds(reads['wheel_right_speed']['observed_at'],reads['wheel_left_speed']['started_at'])
        skews.append(span)
        turning_wheels = 150 <= max(abs(left),abs(right)) <= 1500
        moving += turning_wheels
        ok = (s['quality']['position_available'] and s['quality']['within_pairing_window']
              and 0 < pose['accuracy_mm'] <= 100 and pose['heading_deg'] is not None
              and 0 < (pose['heading_accuracy_deg'] or 0) <= 3 and 0 < span <= 200
              and abs(milliseconds(s['observed_at'],s['started_at'])-s['duration_ms']) <= 20)
        qualified += bool(ok)
        if dt is None or not 0 < dt <= 1500 or not ok or not turning_wheels:
            streak.clear()
        if not ok or not turning_wheels:
            continue
        point = pose['x_mm'],pose['y_mm']
        yaw = pose['heading_deg']
        while streak and any(math.dist(point,p)>180 or abs((yaw-h+180)%360-180)>12 for _,_,p,h in streak):
            streak.pop(0)
        streak.append((index,t,point,yaw))
        start,then,_,_ = streak[0]
        if len(streak)>=4 and milliseconds(t,then)>=3000:
            if not candidates or start>candidates[-1]['end']:
                candidates.append(dict(start=start,flag=index,end=index))
            else:
                candidates[-1]['end']=index
    return dict(samples=len(samples),paired=paired,moving=moving,qualified=qualified,
                median_period_ms=round(median(periods),1) if periods else None,
                max_pair_span_ms=round(max(skews),1) if skews else None,candidates=candidates)
