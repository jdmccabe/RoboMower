"""Last-cut estimates from timed native blade feedback and bounded swept strips."""
from collections import defaultdict
from bisect import bisect_left
import math
import re

from .collector_terrain import _inside, _polygons, _turn
from .cutting_coverage import CELL_MM, SUBCELL_MM, save_square, tile_rows
from .map_locations import serial_number
from .onboard_frame import frame_id, verified_frame


WIDTH_MM = 240  # Owner's 440 iQ label and manufacturer specification.


def identity(sample):
    return sample.get('segment'), tuple(sample.get('boot_identity') or [])


def clock_groups(rows):
    group, previous = [], None
    for sample, received_at in rows:
        valid = all(type(sample.get(k)) is int for k in ('ms_raw','st_raw','cycle'))
        split = (not valid or previous is None or identity(sample) != identity(previous)
                 or sample['ms_raw'] <= previous['ms_raw']
                 or abs((sample['st_raw']-previous['st_raw'])*1000
                        -(sample['ms_raw']-previous['ms_raw'])) > 2000)
        if split and group:
            yield group
            group = []
        if valid: group.append(sample)
        previous = sample if valid else None
    if group: yield group


def point(sample, frame, offset, utc_offset):
    r = sample.get('readings') or {}
    if (not sample.get('complete') or any((r.get(k) or {}).get('value') != 1
                                        for k in ('ready','reliable','trusted'))
        or (r.get('state') or {}).get('value') != 6 or (r.get('activity') or {}).get('value') != 3
        or (r.get('error') or {}).get('value') != 0
        or (r.get('blade_state') or {}).get('running_state') != 2):
        return None
    origin, p = r.get('origin') or {}, r.get('position') or {}
    try:
        if frame_id(origin['latitude_e7'],origin['longitude_e7']) != frame:return None
    except (KeyError, ValueError, TypeError):return None
    values = [p.get(k) for k in ('x_mm','y_mm','heading_tenths','accuracy_xy_mm','accuracy_heading_tenths')]
    rpm, speed = (r.get('blade') or {}).get('measured_rpm'), (r.get('motion') or {}).get('speed_mm_s')
    if (not all(type(v) is int for v in [*values,rpm,speed]) or not 0 < values[3] <= 100
        or not 0 < values[4] <= 10 or rpm < 1000 or not 0 <= speed <= 1000):return None
    x,y,h,accuracy,_ = values
    angle=math.radians(h/10)
    return dict(x=x+offset[0]*math.cos(angle)-offset[1]*math.sin(angle),
                y=y+offset[0]*math.sin(angle)+offset[1]*math.cos(angle),
                heading=h,accuracy=accuracy,speed=speed,cycle=sample['cycle'],ms=sample['ms_raw'],
                when=round(sample['st_raw']*1000+utc_offset))


def can_join(a,b):
    if a is None or b is None:return False
    dt=b['ms']-a['ms']
    if (b['cycle'] != a['cycle']+1 or not 1000 <= dt <= 6000
        or min(a['speed'],b['speed']) < 50 or abs(a['speed']-b['speed']) > 250
        or _turn(a['heading'],b['heading']) > 120):return False
    distance=math.hypot(b['x']-a['x'],b['y']-a['y'])
    predicted=dt*(a['speed']+b['speed'])/2000
    if not 50 <= distance <= 2000 or abs(distance-predicted) > .2*predicted+a['accuracy']+b['accuracy']:
        return False
    bearing=math.degrees(math.atan2(b['y']-a['y'],b['x']-a['x']))*10
    return (max(_turn(a['heading'],bearing),_turn(b['heading'],bearing)) <= 120
            and b['when'] >= a['when'])


def sweep_radius(a,b):
    # Allow gentle corrections, with a circular-arc sagitta allowance removed
    # from the strip. The trajectory is still an estimate, not a measured path.
    distance=math.hypot(b['x']-a['x'],b['y']-a['y'])
    sagitta=distance/2*math.tan(math.radians(_turn(a['heading'],b['heading'])/10)/4)
    return max(0,WIDTH_MM/2-sagitta)


def segment_fraction(x,y,a,b):
    dx,dy=b['x']-a['x'],b['y']-a['y']
    length=dx*dx+dy*dy
    return max(0,min(1,((x-a['x'])*dx+(y-a['y'])*dy)/length)) if length else 0


def capsule(a,b,radius):
    """Only squares wholly inside the modeled cutter sweep are filled."""
    size=SUBCELL_MM
    for row in range(math.floor((min(a['y'],b['y'])-radius)/size),math.floor((max(a['y'],b['y'])+radius)/size)+1):
        for col in range(math.floor((min(a['x'],b['x'])-radius)/size),math.floor((max(a['x'],b['x'])+radius)/size)+1):
            corners=[(col*size+dx,row*size+dy) for dx,dy in ((0,0),(size,0),(size,size),(0,size))]
            if all((x-(a['x']+(b['x']-a['x'])*segment_fraction(x,y,a,b)))**2+
                   (y-(a['y']+(b['y']-a['y'])*segment_fraction(x,y,a,b)))**2 <= radius*radius
                   for x,y in corners):
                t=segment_fraction((col+.5)*size,(row+.5)*size,a,b)
                yield col,row,round(a['when']+(b['when']-a['when'])*t)


def box_crossed(a,b,left,bottom,right,top):
    lo,hi=0.,1.
    dx,dy=b[0]-a[0],b[1]-a[1]
    for p,q in ((-dx,a[0]-left),(dx,right-a[0]),(-dy,a[1]-bottom),(dy,top-a[1])):
        if p==0:
            if q<0:return False
        elif p<0:lo=max(lo,q/p)
        else:hi=min(hi,q/p)
        if lo>hi:return False
    return True


def timing(clocks):
    """Interpolate clock drift, but reject unexplained clock discontinuities."""
    clocks=sorted(clocks,key=lambda a:a['ms_raw'])
    offsets=[(a['offset_lower_ms']+a['offset_upper_ms'])/2 for a in clocks]
    ticks=[a['ms_raw'] for a in clocks]
    # One second of clock quantization at each end plus a generous 1000 ppm
    # drift allowance. A clock step must not silently redate an entire run.
    if any(abs(offsets[i]-offsets[i-1])>2000+(ticks[i]-ticks[i-1])*.001 for i in range(1,len(clocks))):
        return None
    def offset(sample):
        tick=sample['ms_raw'];i=bisect_left(ticks,tick)
        if i==0:return offsets[0]
        if i==len(ticks):return offsets[-1]
        t=(tick-ticks[i-1])/(ticks[i]-ticks[i-1])
        return offsets[i-1]+t*(offsets[i]-offsets[i-1])
    return offset


class Clip:
    def __init__(self,site):
        self.work=_polygons(site,'work_area')
        self.exclusions=_polygons(site,'stay_out')
        self.cache={}
        self.near=defaultdict(list)
        for polygon in self.work+self.exclusions:
            for i,a in enumerate(polygon):
                b=polygon[i-1]
                for x in range(math.floor(min(a[0],b[0])/1000),math.floor(max(a[0],b[0])/1000)+1):
                    for y in range(math.floor(min(a[1],b[1])/1000),math.floor(max(a[1],b[1])/1000)+1):
                        self.near[x,y].append((a,b))
        self.exclusion_boxes=[(p,min(x for x,y in p),min(y for x,y in p),max(x for x,y in p),max(y for x,y in p)) for p in self.exclusions]

    def accepts(self,col,row):
        key=col,row
        if key in self.cache:return self.cache[key]
        left,bottom=col*SUBCELL_MM,row*SUBCELL_MM
        right,top=left+SUBCELL_MM,bottom+SUBCELL_MM
        center=((left+right)/2,(bottom+top)/2)
        valid=any(_inside(center,p) for p in self.work)
        if valid:
            valid=not any(x0<=center[0]<=x1 and y0<=center[1]<=y1 and _inside(center,p)
                          for p,x0,y0,x1,y1 in self.exclusion_boxes)
        if valid:
            # Reject every boundary contact, including exclusions narrower than
            # a display square; no interpolated bridge through a stay-out zone.
            valid=not any(box_crossed(a,b,left,bottom,right,top)
                          for a,b in self.near[math.floor(center[0]/1000),math.floor(center[1]/1000)])
        self.cache[key]=valid
        return valid


def view(snapshot,site,registration,store):
    result=dict(status='needs_registration',cells=[],cell_size_mm=CELL_MM,subcell_size_mm=SUBCELL_MM,
                estimated=True,source='timed_native_wifi_sweeps',width_mm=WIDTH_MM,
                time_uncertainty_ms=None,samples_used=0,joined_segments=0,undated_samples=0,
                note='Estimated last-cut strips use the specified 24 cm cutter and reported position/heading. Unsampled gaps, faults and uncertain fixes remain unknown.')
    frame=verified_frame(snapshot,site,registration)
    if frame is None:return result
    if not re.search(r'440\s*iq',snapshot['mower'].get('model',''),re.I):
        return dict(result,status='needs_dimensions')
    mid=snapshot['mower']['id'];serial=serial_number(snapshot['mower'].get('serial_number'))
    anchors=store.clock_anchors(mid,serial)
    result['status']='needs_time_reference'
    if hasattr(store,'last_cut_samples'):
        rows,result['undated_samples']=store.last_cut_samples(mid,serial)
    else:
        rows=store.terrain_samples(mid,serial)
    by_identity=defaultdict(list)
    for anchor in anchors:by_identity[identity(anchor)].append(anchor)
    tiles=defaultdict(dict);clip=Clip(site);max_uncertainty=0;dated=False
    for group in clock_groups(rows):
        clocks=[a for a in by_identity[identity(group[0])] if group[0]['cycle']<=a['cycle']<=group[-1]['cycle']]
        if not clocks:
            result['undated_samples']+=len(group)
            continue
        offset=timing(clocks)
        if offset is None or len({tuple(a['cutter_offset']) for a in clocks})!=1:
            result['undated_samples']+=len(group)
            continue
        dimensions=clocks[0]['cutter_offset'];dated=True
        extrapolation=max(0,min(a['ms_raw'] for a in clocks)-group[0]['ms_raw'],
                          group[-1]['ms_raw']-max(a['ms_raw'] for a in clocks))
        max_uncertainty=max(max_uncertainty,max(a['offset_upper_ms']-a['offset_lower_ms']+999 for a in clocks)+2000+extrapolation*.001)
        prior=None
        for sample in group:
            current=point(sample,frame,dimensions,offset(sample))
            if current is not None:
                result['samples_used']+=1
                joined=can_join(prior,current)
                if joined:result['joined_segments']+=1
                start=prior if joined else current
                for col,row,when in capsule(start,current,sweep_radius(start,current)):
                    if clip.accepts(col,row):save_square(tiles,site['bounds'],col,row,when)
            prior=current
    result.update(status='ready' if dated else 'needs_time_reference',cells=tile_rows(tiles),
                  time_uncertainty_ms=math.ceil(max_uncertainty) if dated else None)
    return result
