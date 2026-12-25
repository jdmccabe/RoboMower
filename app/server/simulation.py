"""PC-only pattern lab. Reads saved observations, never opens a device or cloud link."""
from collections import Counter
import json
import math
from pathlib import Path
from statistics import median
import struct
import subprocess
import sys
from threading import Lock
from typing import Literal
import time

from fastapi import HTTPException, Request
from pydantic import BaseModel, Field, StrictInt

from . import traction
from .continuous_route import Domain, compile_route, TRANSIT, MISSION, PATH_START, BACKING, measure
from .route_optimizer import optimize, terrain_grades, STEEP
from .simulation_progress import Progress, advanced, coverage
from .collector_terrain import view as terrain_view
from .map_grid import split_leg, CELL_MM
from .collector_visits import position
from .onboard_frame import verified_frame
from .onboard_protocol import parse_record
from .phone_access import is_phone_request

WORKER = Path(__file__).resolve().parents[2]/'firmware-research/simulation/run.py'
LEG = struct.Struct('<iiiiIhhhhhHI')
MAX_LEGS = 120000
NEW_RUN, NO_TILT, NO_DIRECTION, ESTIMATE = 1, 2, 4, 8


class Trial(BaseModel):
    model_config = {'extra':'forbid'}
    revision: StrictInt
    runs: list[list[tuple[StrictInt,StrictInt]]] = Field(min_length=1,max_length=3000)
    speed: StrictInt = Field(ge=100,le=800)
    area: str | None = None
    pattern: Literal["stripes","contours"] | None = None
    estimates: bool = False
    ground: Literal['ideal','firm','damp','slick'] = 'ideal'
    grip_control: bool = True
    detours: bool = False
    finish_on_damp: bool = False
    unknown_slope: StrictInt = Field(default=8,ge=0,le=30)
    optimized: bool = False
    progress: StrictInt = 0
    history: Literal['fresh','resume','next'] = 'fresh'
    keepout: tuple[StrictInt,StrictInt] | None = None


class SaveProgress(BaseModel):
    model_config = {'extra':'forbid'}
    trial_id: str = Field(max_length=40)
    until_ms: StrictInt


def recorded_tracks(rows, frame):
    """Only join consecutive moving mowing fixes in the same recording."""
    tracks, speeds = [], []
    prev = None
    for sample, _ in rows:
        r = sample.get('readings') or {}
        speed = (r.get('motion') or {}).get('speed_mm_s')
        if ((r.get('activity') or {}).get('value') != 3 or (r.get('state') or {}).get('value') != 6
                or (r.get('error') or {}).get('value') != 0 or type(speed) is not int
                or not 0 < speed <= 1000 or type(sample.get('ms_raw')) is not int
                or type(sample.get('cycle')) is not int or not sample.get('boot_identity')):
            prev = None
            continue
        pt = position(sample, frame, lambda _:0)
        if not pt:
            prev = None
            continue
        identity = sample.get('segment'), sample['boot_identity']
        if prev:
            a, group = prev
            dt = pt['ms']-a['ms']
            if (group == identity and pt['cycle']==a['cycle']+1 and 0 < dt <= 6000
                and math.hypot(pt['x']-a['x'],pt['y']-a['y']) <= 1.5*dt+500):
                if not connected:
                    tracks.append([[a['x'],a['y'],0]])
                tracks[-1].append([pt['x'],pt['y'],tracks[-1][-1][2]+dt])
                connected = True
            else:
                connected = False
        else:
            connected = False
        speeds.append(speed)
        prev = pt, identity
    return tracks, max(100,min(800,round(median(speeds)))) if speeds else None


def yard(service, *, with_frame=False):
    # Cold/offline PC startup may use a demo workspace. Only select an
    # unambiguous registered installation from the local map cache.
    maps = service.maps
    mid = service.snapshot['mower']['id'] if service.snapshot.get('source')=='cloud' else None
    if not mid:
        files = list(maps.root.glob('*/latest.json'))
        if len(files)!=1:
            raise ValueError('Select a mower with a saved installation first.')
        mid = json.loads(files[0].read_text(encoding='utf-8'))['mower_id']
    site = maps.read(mid)
    saved = service.locations.read(mid)
    if not site or not saved:
        raise ValueError('Save the EPOS map and installation positions first.')
    serial = saved['serial_number']
    snapshot = dict(source='cloud',mower=dict(id=mid,serial_number=serial))
    registration = service.locations.for_site(snapshot,site)
    frame = verified_frame(snapshot,site,registration)
    if not frame:
        raise ValueError('The saved map and position reference do not match.')
    calibration = service.terrain_survey.calibration(snapshot['mower'])
    rows = service.collector_uploads.terrain_samples(mid,serial)
    class Frozen:
        def terrain_samples(self,*args):
            return rows
    grid = terrain_view(snapshot,site,registration,Frozen(),calibration)['survey']
    tracks,speed = recorded_tracks(rows,frame)
    # No geographic origin, identifiers, network settings or credentials.
    data = dict(features=[{k:f[k] for k in ('kind','shape','points','id','label')} for f in site['features']
                          if f['kind'] in ('work_area','stay_out','other_boundary','connection','transport_path')],
                dock=registration['native']['tower'],entry=registration['native']['entry'],
                tiles=grid['cells']+grid['supplement'], cell_mm=CELL_MM,
                tracks=tracks, speed=speed, samples=len(rows), revision=time.time_ns()//1000)
    return (data,frame) if with_frame else data


def legs(trial, terrain, paths=None):
    if sum(map(len,trial.runs))>MAX_LEGS:
        raise ValueError('Too many waypoints. Increase spacing.')
    previous = None
    for mode,run in paths if paths is not None else ((0,r) for r in trial.runs):
        if paths is None:
            previous = None
        first = True
        for a,b in zip(run,run[1:]):
            if max(map(abs,(*a,*b))) > 10000000:
                raise ValueError('Position outside simulator limits.')
            if a==b:
                continue
            heading = round(math.degrees(math.atan2(b[0]-a[0], b[1]-a[1]))*10)
            if mode & BACKING:
                heading=(heading+3600)%3600-1800
            for p,q in split_leg(a,b):
                key = tuple((x+y)//(2*CELL_MM)*CELL_MM for x,y in zip(p,q))
                cell = terrain.get(key)
                flags = NEW_RUN if previous is None else 0
                if paths is not None:
                    flags |= MISSION | mode | (PATH_START if first else 0)
                first = False
                turn = 0 if previous is None else (heading-previous+1800)%3600-1800
                previous = heading
                slope = roll = pitch = 0
                if cell and cell['quality'] in ('estimated','consensus','provisional','track'):
                    if trial.estimates:
                        flags |= ESTIMATE
                    else:
                        cell = None
                if cell is None:
                    flags |= NO_TILT|NO_DIRECTION
                else:
                    slope = round(cell['slope_deg']*10)
                    if cell.get('downhill'):
                        delta = math.radians(cell['downhill']['bearing_deg']-heading/10)
                        grade = math.tan(math.radians(slope/10))
                        roll = round(10*math.degrees(math.atan(grade*math.sin(delta))))
                        pitch = round(10*math.degrees(math.atan(grade*math.cos(delta))))
                    elif slope:
                        flags |= NO_DIRECTION
                yield (*p,*q,round(math.dist(p,q)),heading,slope,roll,pitch,turn,trial.speed,flags)


def emulate(data, *, order=False):
    args={True:['--order'],False:[],'rank':['--rank'],'grip':['--grip']}[order]
    try:
        return subprocess.run([sys.executable,'-I',str(WORKER),*args],input=data,capture_output=True,
                              timeout=80,check=True).stdout
    except (OSError,subprocess.SubprocessError) as exc:
        raise ValueError('ARM simulation failed. Check Unicorn and rebuild the local core with firmware-research/simulation/build.py.') from exc


def simulate(trial, snapshot, saved=None):
    if trial.revision != snapshot['revision']:
        raise ValueError('The yard snapshot changed. Reload the simulator.')
    if trial.finish_on_damp and not (trial.detours and trial.optimized and trial.grip_control
                                     and trial.ground=='slick'):
        raise ValueError('A damp follow-up requires a controlled slick detour trial.')
    terrain = {(c['x_mm'],c['y_mm']):c for c in snapshot['tiles']}
    if 'features' not in snapshot or not trial.area:
        raise ValueError('Select a registered work area.')
    if sum(map(len,trial.runs))>MAX_LEGS:
        raise ValueError('Too many waypoints. Increase spacing.')
    if trial.keepout is not None:
        x,y=trial.keepout
        if max(abs(x),abs(y))>10000000:
            raise ValueError('Keep-out outside simulation limits.')
        box=dict(kind='stay_out',shape='polygon',id='trial-box',
                 points=[(x-1000,y-1000),(x+1000,y-1000),(x+1000,y+1000),(x-1000,y+1000)])
        snapshot={**snapshot,'features':[*snapshot['features'],box]}
    if trial.history!='fresh' and (not trial.optimized or not saved or not saved['version']
                                   or saved['version']!=trial.progress):
        raise ValueError('Saved cut changed. Reload the yard before resuming.')
    if trial.optimized:
        domain=Domain(snapshot,trial.area)
        prior=coverage(saved) if trial.history=='resume' else None
        ages={(x,y):stamp for x,y,stamp in saved['ages']} if trial.history!='fresh' else {}
        mission=optimize(domain,trial,snapshot,emulate,prior,ages,terrain)
        if mission is None:
            return dict(complete=True,trace=[],duration_ms=0,distance_mm=0,runs=0,
                        saved_m2=domain.target.area/1e6,missed_m2=0)
    else:
        mission=compile_route(snapshot,trial,emulate)
    grades=terrain_grades(snapshot,trial.estimates)
    result=execute(trial,terrain,mission,grades)
    if (trial.history=='resume' and result.get('detours') and result['returned']
            and result['missed_m2']>0 and
            result['reachable_m2']-result['saved_m2']-result['missed_m2']<1e-6):
        # The same slick conditions can otherwise schedule the very same rim
        # again on every resume without gaining even one square millimetre.
        return dict(deferred_only=True,trace=[],duration_ms=0,distance_mm=0,runs=0,
                    saved_m2=result['saved_m2'],missed_m2=result['missed_m2'])
    # A second explicit scenario starts only after a verified station return.
    # The first trip retains its original target, missed area and trace.
    if trial.finish_on_damp and result['returned'] and result['missed_m2']>0:
        interim=advanced(saved,trial.history,result['trace'],result['duration_ms'])
        continuation=trial.model_copy(update=dict(ground='damp',finish_on_damp=False,
                                                  history='resume',progress=interim['version']))
        ages={(x,y):stamp for x,y,stamp in interim['ages']}
        second=optimize(domain,continuation,snapshot,emulate,coverage(interim),ages,terrain)
        if second is not None:
            result['followup']=execute(continuation,terrain,second,grades)
    return result


def execute(trial,terrain,mission=None,grades=None):
    """Run a compiled mission. Bare leg batches are for controller unit tests only."""
    plan = []
    for leg in legs(trial, terrain, mission.paths if mission else None):
        if len(plan)>=MAX_LEGS:
            raise ValueError('Simulation too long. Increase spacing.')
        plan.append(leg)
    if not plan:
        raise ValueError('No traversable paths at these settings.')
    output = emulate(b''.join(LEG.pack(*leg) for leg in plan))
    if len(output)!=len(plan)*96:
        raise ValueError('Incomplete ARM trace.')
    trace=[]
    now = 0
    for i,leg in enumerate(plan):
        r = parse_record(output[i*96:i*96+96])
        start, end = r['imu_clock_raw'], r['monotonic_ms']
        flags = r['flags']
        if (r['sequence']!=i or not now<=start<end or (r['x_mm'],r['y_mm'])!=leg[2:4]
                or r['heading_tenths']!=leg[5] or flags!=leg[-1] or r['yaw_tenths']!=leg[9]
                or (r['wheel_left_mm_s']<0)!=bool(flags & BACKING)
                or r['wheel_left_mm_s']!=r['wheel_right_mm_s']
                or r['blade_state']!=(0 if flags & TRANSIT else 2)
                or r['mower_state']!=(7 if mission and i==len(plan)-1 else 6)):
            raise ValueError('ARM trace diverged from the simulated course.')
        now = end
        trace.append([start,end,*leg[:4],r['heading_tenths'],r['wheel_left_mm_s'],
                      None if flags & NO_TILT else r['slope_tenths'],flags])
    grip=None
    completed=len(plan)
    if trial.ground!='ideal':
        trace,completed,grip=traction.run(plan,trace,terrain,trial,emulate)
    metrics = measure(mission, plan, completed) if mission else {}
    if mission and mission.detours is not None:
        metrics['detours']=mission.detours
    totals = Counter(distance_mm=0,cut_mm=0,travel_mm=0,pivot_ms=0,turns=0,
                     runs=0,turn_tenths=0,steep_turns=0,unknown_turns=0,steep_turn_tenths=0)
    now=0
    for i,(leg,row) in enumerate(zip(plan,trace)):
        start,end=row[:2]
        flags=leg[-1]
        if i==completed:
            if grip['halt']['phase']=='pivot' or grip['halt']['reason']=='hold':
                break
        else:
            totals['distance_mm'] += leg[4]
            totals['travel_mm' if flags & TRANSIT else 'cut_mm'] += leg[4]
            totals['unknown_mm' if flags & NO_TILT else 'estimated_mm' if flags & ESTIMATE else 'measured_mm'] += leg[4]
        angle = abs(leg[9])
        totals['turns'] += angle>=300
        slope = (grades or {}).get((leg[0]//CELL_MM,leg[1]//CELL_MM))
        if slope is None:
            totals['unknown_turns'] += angle>=300
        elif slope>=STEEP:
            totals['steep_turns'] += angle>=300
            totals['steep_turn_tenths'] += angle
        totals['pivot_ms'] += start-now
        totals['turn_tenths'] += abs(leg[9])
        totals['runs'] += bool(flags & NEW_RUN)
        now=end
    return dict(trace=trace,duration_ms=trace[-1][1],traction=grip,**totals,**metrics)


def mount_simulation(app, service):
    # No command handler, live state, scheduler or receiver writes in this API.
    lock = Lock()
    current = progress = None

    def acquire(request):
        if is_phone_request(request.scope):
            raise HTTPException(403,'Use the simulator on this PC.')
        if not lock.acquire(blocking=False):
            raise HTTPException(409,'A simulation is already running.')

    @app.get('/api/simulation/yard')
    def get_yard(request: Request):
        nonlocal current,progress
        acquire(request)
        try:
            data,frame = yard(service,with_frame=True)
            progress = Progress(service.maps.root.parent/'simulation',frame)
            data['progress'] = progress.read()['version']
            current = data
            return current
        finally:
            lock.release()

    @app.post('/api/simulation/run')
    def run(request: Request, trial: Trial):
        acquire(request)
        try:
            if not current:
                raise ValueError('Load the saved yard first.')
            history=progress.read()
            result=simulate(trial,current,history)
            progress.remember(result,history['version'],trial.history)
            return result
        finally:
            lock.release()

    @app.post('/api/simulation/save')
    def save(request: Request, body: SaveProgress):
        acquire(request)
        try:
            if not progress:
                raise ValueError('Load the saved yard first.')
            return progress.save(body.trial_id,body.until_ms)
        finally:
            lock.release()
