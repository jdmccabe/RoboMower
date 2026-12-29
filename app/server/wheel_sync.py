"""Timing evidence for one continuous wheel/IMU capture. Never authorizes motion."""
from collections import Counter
from math import degrees
from statistics import median
from .wheel_study import MODEL_TRACK_MM

ORDER = ('wheel_left_speed', 'imu_orientation', 'wheel_right_speed', 'odometry_pose')
MAX_MS = 250  # PC recovery experiment, not a measured sensor guarantee
MAX_CLOCK_RESIDUAL_MS = 60


def integer(n, lo, hi):
    return type(n) is int and lo <= n <= hi


def frame_issue(f):
    if f.get('complete') is not True or f.get('ready') is not True:
        return 'incomplete_or_unready'
    if not integer(f.get('reference_ms'), 0, 2**32-1) or not integer(f.get('index'), 0, 2**32-1):
        return 'clock_missing'
    if not integer(f.get('imu_ms'), 0, 65535) or not integer(f.get('pose_ticks'), 0, 2**32-1):
        return 'clock_missing'
    if not integer(f.get('yaw_tenths'), -3600, 3600):
        return 'yaw_missing'
    if not all(integer(f.get(side), -1500, 1500) for side in ('left', 'right')):
        return 'wheel_missing_or_out_of_range'
    if not integer(f.get('imu_reliability_raw'), 0, 255):
        return 'reliability_missing'
    return None


def interval(a, b):
    """Pair two successive frames. Never interpolate through a break."""
    problem = frame_issue(a) or frame_issue(b)
    if problem:
        return problem, None
    if a.get('session') is None or a['session'] != b.get('session') or b['index'] != a['index']+1:
        return 'discontinuity', None
    if a['imu_reliability_raw'] != b['imu_reliability_raw']:
        return 'reliability_changed', None
    dt = (b['imu_ms']-a['imu_ms']) % 65536
    pose_dt = (b['pose_ticks']-a['pose_ticks']) % 2**32
    # The fusion clock units are undocumented. Compare increments under the
    # millisecond hypothesis. Never use its absolute value as the IMU epoch.
    host_dt = b['reference_ms']-a['reference_ms']
    if a.get('unsequenced') or b.get('unsequenced'):
        # The finite profile requests 100 ms. Without a sequence counter,
        # split rather than bridge a possible dropped recording.
        if not 75 <= host_dt <= 150:
            return 'uncertain_continuity', None
    if not all(0 < v <= MAX_MS for v in (dt, pose_dt, host_dt)):
        return 'clock_gap_or_repeat', None
    # BLE reads are sequential. Compare each clock to its own receipt
    # interval rather than mistaking changes in query latency for clock drift.
    # A native file only has one reference time per recording.
    pose_ref=host_dt
    if 'pose_receipt_ms' in a or 'pose_receipt_ms' in b:
        for f in (a,b):
            if not integer(f.get('pose_receipt_ms'), f['reference_ms'], f['reference_ms']+MAX_MS):
                return 'clock_missing', None
        pose_ref=b['pose_receipt_ms']-a['pose_receipt_ms']
        if not 0 < pose_ref <= MAX_MS:
            return 'clock_gap_or_repeat', None
    residual=(dt-host_dt)-(pose_dt-pose_ref)
    if max(abs(residual), abs(dt-host_dt), abs(pose_dt-pose_ref)) > MAX_CLOCK_RESIDUAL_MS:
        return 'clock_disagreement', None
    turn = (b['yaw_tenths']-a['yaw_tenths']+1800) % 3600-1800
    if abs(turn) > 900:
        return 'yaw_jump', None
    return None, dict(index=a['index'], duration_ms=dt, reference_delta_ms=host_dt,
                      pose_delta_raw=pose_dt, clock_residual_ms=residual,
                      left_mm_s=a['left'], right_mm_s=a['right'],
                      imu_delta_deg=turn/10, imu_reliability_raw=a['imu_reliability_raw'])


def summarize(frames):
    issues = Counter()
    segments = []
    current = []
    for a, b in zip(frames, frames[1:]):
        reason, row = interval(a, b)
        if reason:
            issues[reason] += 1
            current = []
            continue
        if not current:
            segments.append(current)
        current.append(row)
    rows = [row for segment in segments for row in segment]
    offsets = [max(abs(f['left_receipt_ms']-f['reference_ms']),abs(f['right_receipt_ms']-f['reference_ms']))
               for f in frames if 'left_receipt_ms' in f and 'right_receipt_ms' in f]
    return dict(frames=len(frames), intervals=len(rows), rejected=dict(issues),
                median_worst_receipt_offset_ms=median(offsets) if offsets else None,
                max_receipt_offset_ms=max(offsets,default=None),
                median_interval_ms=median(r['duration_ms'] for r in rows) if rows else None,
                longest_ms=max((sum(r['duration_ms'] for r in s) for s in segments), default=0),
                segments=segments, wheel_acquisition_time_known=False, motion_qualified=False)


def _wheel_distance(frames,side,start,end):
    """Integrate linearly between receptions, clipped to the common IMU window."""
    key=side+'_receipt_ms'
    times=[f.get(key) for f in frames]
    if (not all(integer(t,0,2**32-1) and abs(t-f['reference_ms'])<=MAX_MS
                for t,f in zip(times,frames))
            or not times[0]<=start<end<=times[-1]):
        return None
    distance=0
    for i,(a,b) in enumerate(zip(times,times[1:])):
        if not 0<b-a<=MAX_MS:return None
        lo,hi=max(a,start),min(b,end)
        if hi<=lo:continue
        v=frames[i][side]
        rate=(frames[i+1][side]-v)/(b-a)
        distance+=(v+rate*((lo-a)+(hi-a))/2)*(hi-lo)/1000
    return distance


def compare_turns(frames):
    """Research only. Compare signed turns without replacing sensor timestamps."""
    windows=[]
    offset=0
    while offset<len(frames):
        stop=offset+1
        while stop<len(frames) and interval(frames[stop-1],frames[stop])[0] is None:
            stop+=1
        group=frames[offset:stop]
        offset=stop
        if len(group)<4:continue
        # Leave a reading at either end for interpolation. The two wheels
        # are read on different sides of the IMU query.
        start,end=group[1]['reference_ms'],group[-2]['reference_ms']
        left,right=(_wheel_distance(group,k,start,end) for k in ('left','right'))
        if left is None or right is None:continue
        turns=[((b['yaw_tenths']-a['yaw_tenths']+1800)%3600-1800)/10
               for a,b in zip(group[1:-2],group[2:-1])]
        windows.append(dict(first=group[1]['index'],last=group[-2]['index'],duration_ms=end-start,
                            left_mm=left,right_mm=right,model_deg=degrees((right-left)/MODEL_TRACK_MM),
                            imu_deg=sum(turns),imu_travel_deg=sum(map(abs,turns))))
    return dict(windows=windows,assumed_track_mm=MODEL_TRACK_MM,source='bluetooth_receipts',
                motion_qualified=False)
