"""Fixed read-only wheel study. No calibration, commands or cutting credit."""
import math
from datetime import datetime
from statistics import median

FORMAT = 'robomower-wheel-study-v1'
MAX_SAMPLES = 60
SECONDS = 30
# Matches the simulator track assumption. Not a measured axle width or a
# control threshold. Report the underlying measurements for field calibration.
MODEL_TRACK_MM = 400
KEYS = ('ready_before','reliable_before','pose_before','wheel_left_speed',
        'wheel_right_speed','driver_speed','pose_after','reliable_after','ready_after',
        'wheel_left_rotation','wheel_right_rotation','orientation','slope','sensor_ok',
        'blade_rpm','mower_state','mower_activity')


def profile(schema):
    by_key = {s['key']: s for s in schema['sample']}
    return [by_key[k] for k in KEYS]


def milliseconds(new, old):
    return (datetime.fromisoformat(new)-datetime.fromisoformat(old)).total_seconds()*1000


def motion_mode(left,right):
    """Separate signs keep changes of maneuver out of the same evidence window."""
    peak=max(abs(left),abs(right))
    if peak>1500:return None
    if left*right<0 and min(abs(left),abs(right))>=100 and abs(left+right)<=.2*peak:
        return 'pivot'
    if peak<150:return None
    if left*right<=0:return 'asymmetric'
    return 'forward' if left>0 else 'reverse'


def angle_distance(a,b):
    return abs((a-b+180)%360-180)


def turn_comparison(samples,start,end):
    """Compare continuous opposing wheels with pose and orientation yaw.

    Each channel uses its own receipt times. These are sequential observations,
    not synchronized sensors. A mismatch with assumed track width is not a
    diagnosis of spin. Keep signed angles so direction reversals are visible.
    """
    rows=samples[start:end+1]
    def travel(side):
        key=f'wheel_{side}_speed'
        def time(s):return s['read_windows'][key]['observed_at']
        def speed(s):return s['motion'][side+'_mm_s']
        return sum((speed(a)+speed(b))*milliseconds(time(b),time(a))/2000
                   for a,b in zip(rows,rows[1:]))
    def angle(group,key):
        values=[s[group][key] for s in rows]
        if None in values:return None
        return sum((b-a+180)%360-180 for a,b in zip(values,values[1:]))
    model=math.degrees((travel('right')-travel('left'))/MODEL_TRACK_MM)
    heading=angle('position','heading_deg')
    imu=angle('orientation','yaw_deg') if all(s['orientation']['sensor_ok'] for s in rows) else None
    review=(imu is not None and abs(heading-imu)<=12 and abs(model)>=45
            and max(abs(heading),abs(imu))+6<.70*abs(model))
    return dict(start=start,end=end,model_deg=round(model,1),heading_deg=round(heading,1),
                orientation_deg=None if imu is None else round(imu,1),review=review)


def summarize(samples):
    """Screen for sustained wheel motion with little translation AND little yaw.

    A stationary center during a successful pivot is expected. Even a positive
    result is a review candidate only. Sequential getter replies cannot prove
    slip or distinguish lost traction from contact with tall grass.
    """
    periods, skews, streak, candidates, drift, weak_turns = [], [], [], [], [], []
    moving = paired = qualified = pivot = usable_motion = 0
    previous = last_mode = None
    run = []
    turns=[]
    turn_start=None
    differential = 0.
    yaw_travel = 0.
    longest = 0
    def flag(events,start,index):
        if not events or start>events[-1]['end']:
            events.append(dict(start=start,flag=index,end=index))
        else:
            events[-1]['end']=index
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
            run.clear()
            turn_start=None
            continue
        paired += 1
        span = milliseconds(reads['wheel_right_speed']['observed_at'],reads['wheel_left_speed']['started_at'])
        skews.append(span)
        mode = motion_mode(left,right)
        direction = mode,left>0,right>0
        moving += mode is not None
        pivot += mode=='pivot'
        ok = (s['quality']['position_available'] and s['quality']['within_pairing_window']
              and 0 < pose['accuracy_mm'] <= 100 and pose['heading_deg'] is not None
              and 0 < (pose['heading_accuracy_deg'] or 0) <= 3 and 0 < span <= 200
              and abs(milliseconds(s['observed_at'],s['started_at'])-s['duration_ms']) <= 20)
        qualified += bool(ok)
        # A real turn can alternate fast and slow wheel speeds without a
        # direction change. Preserve it separately from the balanced-pivot test.
        if ok and left*right<0 and max(abs(left),abs(right))<=1500:
            if (turn_start is None or not 0<dt<=1500 or
                left*samples[index-1]['motion']['left_mm_s']<=0 or
                any(not 0<milliseconds(reads[k]['observed_at'],samples[index-1]['read_windows'][k]['observed_at'])<=1500
                    for k in ('wheel_left_speed','wheel_right_speed','orientation'))):
                turn_start=index
                turns.append([index,index])
            else:
                turns[-1][1]=index
        else:
            turn_start=None
        if dt is None or not 0 < dt <= 1500 or not ok or not mode or direction!=last_mode:
            streak.clear()
            run.clear()
        last_mode=direction
        if not ok or not mode:
            continue
        usable_motion+=1
        point = pose['x_mm'],pose['y_mm']
        yaw = pose['heading_deg']
        if not run:
            differential=yaw_travel=0.
        elif mode=='pivot':
            prev=samples[index-1]['motion']
            differential+=(abs(left-right)+abs(prev['left_mm_s']-prev['right_mm_s']))*.5*dt/1000
            yaw_travel+=angle_distance(yaw,run[-1][3])
            # Each pair is sequential. Require three valid pairs and enough
            # wheel travel for a measurable turn. Keep this an advisory only.
            expected=math.degrees(differential/MODEL_TRACK_MM)
            if len(run)>=2 and expected>=45 and yaw_travel+6<.70*expected:
                flag(weak_turns,run[0][0],index)
                weak_turns[-1].update(yaw_deg=round(yaw_travel,1),model_deg=round(expected,1),
                                      differential_mm=round(differential))
        run.append((index,t,point,yaw,pose['accuracy_mm']))
        if len(run)>=4:
            longest=max(longest,milliseconds(t,run[0][1]))
        # A sliding pivot may move far enough to escape the stationary screen.
        # Compare only a short continuous window of balanced opposing wheels.
        if mode=='pivot' and len(run)>=4:
            for j in range(len(run)-4,-1,-1):
                first,at,origin,_,accuracy=run[j]
                if milliseconds(t,at)<3000:continue
                if (math.dist(point,origin)>180+accuracy+pose['accuracy_mm']
                    and all(angle_distance(a[3],b[3])<=12 for a in run[j:] for b in run[j:])):
                    flag(drift,first,index)
                break
        while streak and any(math.dist(point,p)>180 or angle_distance(yaw,h)>12 for _,_,p,h in streak):
            streak.pop(0)
        streak.append((index,t,point,yaw))
        start,then,_,_ = streak[0]
        if len(streak)>=4 and milliseconds(t,then)>=3000:
            flag(candidates,start,index)
    return dict(samples=len(samples),paired=paired,moving=moving,qualified=qualified,
                turns=[turn_comparison(samples,a,b) for a,b in turns if b-a>=2],
                pivots=pivot,usable_motion=usable_motion,longest_run_ms=round(longest,1),pivot_drift=drift,
                weak_turns=weak_turns,model_track_mm=MODEL_TRACK_MM,
                median_period_ms=round(median(periods),1) if periods else None,
                max_pair_span_ms=round(max(skews),1) if skews else None,candidates=candidates)
