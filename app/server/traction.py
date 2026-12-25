"""Offline traction experiment. No terrain or friction value is a field limit."""
import math
import struct
from collections import Counter

from .continuous_route import TRANSIT, BACKING
from .map_grid import CELL_MM

# Hypothetical available force / normal load, in thousandths.
GRIP = {'firm':600,'damp':460,'slick':300}
INPUT = struct.Struct('<5H')
OUTPUT = struct.Struct('<2H')
PROVISIONAL = {'estimated','consensus','provisional','track'}


def surface(cell,estimates,fallback):
    if not cell or cell.get('slope_deg') is None or (not estimates and cell['quality'] in PROVISIONAL):
        return fallback,None,'unknown'
    origin='estimated' if cell['quality'] in PROVISIONAL else 'measured'
    return cell['slope_deg'],(cell.get('downhill') or {}).get('bearing_deg'),origin


def load(ground,heading,turn=0):
    """Normalized force ratio for holding a pivot or rolling at low speed."""
    slope,bearing,_=ground
    if not 0<=slope<80:
        raise ValueError('Grade outside the traction model.')
    grade=math.tan(math.radians(slope))
    if bearing is None:
        # Do not presume the favorable direction on an unoriented tile.
        return math.ceil(1000*(1.06*grade+.040 if turn else grade+.035))
    end=heading/10-bearing
    if turn:
        # Worst lateral component through the whole swept heading interval.
        lo,hi=sorted((end-turn/10,end))
        crosses=math.ceil((lo-90)/180)<=math.floor((hi-90)/180)
        cross=1 if crosses else max(abs(math.sin(math.radians(a))) for a in (lo,hi))
        demand=grade*(1+.06*cross)+.040
    else:
        theta=math.radians(end)
        demand=math.hypot(grade*math.sin(theta),grade*math.cos(theta)-.035)
    return math.ceil(1000*demand)


def demand(base,rate,angle=0):
    if angle:
        return base+210*min(1,abs(angle)/900)*(rate/600)**2
    return base+60*(rate/300)**2


def efficiency(force,mu):
    """Synthetic ground progress / wheel motion. Full saturation means spin."""
    if force>=mu:
        return 0.
    progress=1-max(0,(force/mu-.86)/.14)**2
    return progress if progress>=.01 else 0.


def inputs(plan,trace,terrain,estimates,fallback):
    for leg,row in zip(plan,trace,strict=True):
        x,y,u,v=leg[:4]
        pivot=surface(terrain.get((x//CELL_MM*CELL_MM,y//CELL_MM*CELL_MM)),estimates,fallback)
        drive=surface(terrain.get(tuple(n//(2*CELL_MM)*CELL_MM for n in (x+u,y+v))),estimates,fallback)
        angle=leg[9]
        travel_heading=leg[5]+(1800 if leg[-1] & BACKING else 0)
        yield (abs(row[7]),abs(angle),load(drive,travel_heading),load(pivot,leg[5],angle) if angle else 0,
               drive,pivot)


def approach(plan,rows,commands,mu):
    """Stop at an earlier leg boundary if even a crawl would exceed the grip reserve."""
    for i,(speed,yaw) in enumerate(commands):
        if speed and yaw:
            continue
        request,angle,travel,rotation,drive,pivot=rows[i]
        slope,_,source=drive if yaw else pivot
        force=demand(travel,request) if yaw else demand(rotation,600,angle)
        index=i
        distance=0
        while index and distance<600:
            index-=1
            distance+=plan[index][4]
        return index,dict(reason='hold',x=plan[index][0],y=plan[index][1],
                          hazard_x=plan[i][0],hazard_y=plan[i][1],lead_mm=distance,
                          phase='drive' if yaw else 'pivot',source=source,slope=slope,
                          load=round(force/mu,3),command=0,requested=request if yaw else 600,slip=0)
    return None,None


def run(plan,trace,terrain,trial,emulator):
    """Integrate actual motion. Never give a stalled phase its planned endpoint."""
    mu=GRIP[trial.ground]
    rows=list(inputs(plan,trace,terrain,trial.estimates,trial.unknown_slope))
    if trial.grip_control:
        raw=b''.join(INPUT.pack(*r[:4],mu) for r in rows)
        reply=emulator(raw,order='grip')
        if len(reply)!=len(rows)*OUTPUT.size:
            raise ValueError('Incomplete traction response.')
        commands=list(OUTPUT.iter_unpack(reply))
    else:
        commands=[(r[0],600) for r in rows]
    stop,hazard=approach(plan,rows,commands,mu) if trial.grip_control else (None,None)
    counts=Counter(limited_pivots=0,limited_drives=0,slip_pivots=0,slip_drives=0,
                   spin_risk_pivots=0,spin_risk_drives=0,steep_spin_risks=0,
                   unknown_spin_risks=0,peak_loss=0.,slip_mm=0.,slip_degrees=0.,slip_ms=0)
    executed=[]
    now=0
    halt=None
    marks={}
    for i,(leg,row,data,(drive_rate,yaw)) in enumerate(zip(plan,trace,rows,commands,strict=True)):
        speed,angle,travel_load,pivot_load,ground,pivot=data
        if not (0<=drive_rate<=speed and 0<=yaw<=600):
            raise ValueError('Invalid traction command.')
        if i==stop and not halt:
            halt=dict(hazard,time=now)
        start=now
        for phase,rate,request,base,soil,turn in (
                ('pivot',yaw,600,pivot_load,pivot,angle),('drive',drive_rate,speed,travel_load,ground,0)):
            if phase=='pivot' and not angle:
                continue
            slope,_,source=soil
            unguarded=demand(base,request,turn)
            if not efficiency(unguarded,mu):
                counts['spin_risk_'+phase+'s']+=1
                counts['unknown_spin_risks']+=source=='unknown'
                counts['steep_spin_risks']+=bool(turn and source=='measured' and slope>=10)
            # Continue assessing the reference route after a halt, but do
            # not accumulate movement, elapsed time or cuts beyond that point.
            if halt:
                continue
            force=demand(base,rate,turn)
            progress=efficiency(force,mu) if rate else 0
            if progress==0 or rate<request or progress<1:
                key=(leg[0]//CELL_MM,leg[1]//CELL_MM,phase)
                point=dict(x=leg[0],y=leg[1],time=now,phase=phase,source=source,slope=slope,
                           load=round(unguarded/mu,3),command=rate,requested=request,
                           slip=round(1-progress,4) if rate else 0)
                if not progress:
                    halt=dict(point,reason='spin')
                    continue
                if key not in marks or (point['slip'],point['load'])>(marks[key]['slip'],marks[key]['load']):
                    marks[key]=point
            counts['peak_loss']=max(counts['peak_loss'],1-progress)
            counts['limited_'+phase+'s']+=rate<request
            counts['slip_'+phase+'s']+=progress<1
            span=angle if turn else leg[4]
            duration=math.ceil(span*1000/(rate*progress))
            counts['slip_ms']+=duration-math.ceil(span*1000/rate)
            counts['slip_degrees' if turn else 'slip_mm']+=span*(1/progress-1)/(10 if turn else 1)
            now+=duration
            if turn:
                start=now
        if not halt:
            velocity=drive_rate*progress*(-1 if leg[-1] & BACKING else 1)
            executed.append([start,now,*row[2:7],round(velocity,1),*row[8:]])
    completed=len(executed)
    if halt:
        # One stationary frame makes the hold visible even on the first leg.
        x,y=halt['x'],halt['y']
        heading=executed[-1][6] if executed else trace[0][6]
        if halt['reason']=='spin' and halt['phase']=='drive':
            heading=trace[completed][6]
        executed.append([now,now+1,x,y,x,y,heading,0,None,TRANSIT])
    return executed,completed,dict(ground=trial.ground,control=trial.grip_control,mu=mu/1000,
                                   unknown_slope=trial.unknown_slope,halt=halt,
                                   hotspots=sorted(marks.values(),key=lambda p:-p['load']),**counts)
