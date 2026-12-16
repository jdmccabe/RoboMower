"""Whole-tile last visits from position history, independent of blade feedback."""
from collections import defaultdict
import math

from .collector_last_cut import identity, timing
from .collector_terrain import _mowable, _polygons
from .map_locations import serial_number
from .onboard_frame import frame_id, verified_frame

CELL_MM=250


def monotonic_groups(rows):
    group=[];previous=None
    for sample,_ in rows:
        valid=all(type(sample.get(k)) is int for k in ('ms_raw','st_raw','cycle'))
        if (not valid or previous is None or identity(sample)!=identity(previous)
            or sample['ms_raw']<=previous['ms_raw']
            or abs((sample['st_raw']-previous['st_raw'])*1000
                   -(sample['ms_raw']-previous['ms_raw']))>5000):
            if group:yield group
            group=[]
        if valid:group.append(sample)
        previous=sample if valid else None
    if group:yield group


def timed_segments(group,clocks):
    """A conflicting clock reference must not erase the stable history before it."""
    runs=[]
    for anchor in sorted(clocks,key=lambda a:a['ms_raw']):
        if not runs or timing([runs[-1][-1],anchor]) is None:runs.append([])
        runs[-1].append(anchor)
    for i,run in enumerate(runs):
        # An isolated reference after a clock step is not enough to redate
        # earlier observations. Keep established runs and leave the transition
        # gap undated instead of rejecting the entire recording.
        if len(runs)>1 and len(run)<2 and i>0:continue
        lower=group[0]['cycle'] if i==0 else run[0]['cycle']
        upper=group[-1]['cycle'] if i==len(runs)-1 else run[-1]['cycle']
        part=[s for s in group if lower<=s['cycle']<=upper]
        if part:yield part,timing(run)


def position(sample,frame,offset):
    r=sample.get('readings') or {};p=r.get('position') or {};o=r.get('origin') or {}
    try:
        if frame_id(o['latitude_e7'],o['longitude_e7'])!=frame:return None
    except (KeyError,ValueError,TypeError):return None
    x,y,accuracy=(p.get(k) for k in ('x_mm','y_mm','accuracy_xy_mm'))
    if (not all(type(v) is int for v in (x,y,accuracy)) or not 0<accuracy<=250
        or any((r.get(k) or {}).get('value')!=1 for k in ('ready','reliable','trusted'))):return None
    # Blade state, mower activity, faults, RPM, and heading are deliberately
    # irrelevant: a reliable position establishes a visit in any operating mode.
    return dict(x=x,y=y,cycle=sample['cycle'],ms=sample['ms_raw'],
                when=round(sample['ms_raw']+offset(sample)))


def traversed(a,b):
    """Grid traversal with latest visit time in every crossed tile."""
    dx,dy=b['x']-a['x'],b['y']-a['y']
    cuts={0.,1.}
    for start,end,delta in ((a['x'],b['x'],dx),(a['y'],b['y'],dy)):
        if delta:
            for line in range(math.floor(min(start,end)/CELL_MM)+1,math.ceil(max(start,end)/CELL_MM)):
                t=(line*CELL_MM-start)/delta
                if 0<t<1:cuts.add(t)
    ordered=sorted(cuts)
    for left,right in zip(ordered,ordered[1:]):
        t=(left+right)/2
        yield (math.floor((a['x']+t*dx)/CELL_MM),math.floor((a['y']+t*dy)/CELL_MM),
               round(a['when']+right*(b['when']-a['when'])))
    yield math.floor(b['x']/CELL_MM),math.floor(b['y']/CELL_MM),b['when']


def view(snapshot,site,registration,store):
    result=dict(status='needs_registration',cell_size_mm=CELL_MM,cells=[],samples_used=0,
                connected_pairs=0,undated_samples=0,source='native_position_visits',
                note='Whole tiles show the latest mower visit, independent of blade state. Gray means no dated visit. Short continuous tracks are interpolated; this is not proof of cutting.')
    frame=verified_frame(snapshot,site,registration)
    if frame is None:return result
    mid=snapshot['mower']['id'];serial=serial_number(snapshot['mower'].get('serial_number'))
    anchors=defaultdict(list)
    for a in store.clock_anchors(mid,serial):
        # Convert an observed source-clock reference into UTC minus native
        # elapsed milliseconds. This dates earlier samples in the SAME boot/
        # recording counter even when the adjustable wall clock was corrected.
        delta=a['st_raw']*1000-a['ms_raw']
        anchors[identity(a)].append(dict(a,offset_lower_ms=a['offset_lower_ms']+delta,
                                         offset_upper_ms=a['offset_upper_ms']+delta))
    if hasattr(store,'last_cut_samples'):rows,result['undated_samples']=store.last_cut_samples(mid,serial)
    else:rows=store.terrain_samples(mid,serial)
    work,excluded=_polygons(site,'work_area'),_polygons(site,'stay_out')
    visits={};dated=False
    def save(x,y,when):visits[x,y]=max(visits.get((x,y),when),when)
    for group in monotonic_groups(rows):
        clocks=[a for a in anchors[identity(group[0])] if group[0]['cycle']<=a['cycle']<=group[-1]['cycle']]
        segments=list(timed_segments(group,clocks))
        result['undated_samples']+=len(group)-sum(len(part) for part,_ in segments)
        for part,translate in segments:
            dated=True;previous=None
            for sample in part:
                current=position(sample,frame,translate)
                if current is None or not _mowable((current['x'],current['y']),work,excluded):
                    previous=None;continue
                result['samples_used']+=1
                save(current['x']//CELL_MM,current['y']//CELL_MM,current['when'])
                if previous:
                    dt=current['ms']-previous['ms']
                    distance=math.hypot(current['x']-previous['x'],current['y']-previous['y'])
                    if (current['cycle']==previous['cycle']+1 and 0<dt<=6000
                        and distance<=1500*dt/1000+500 and current['when']>=previous['when']):
                        result['connected_pairs']+=1
                        for x,y,when in traversed(previous,current):
                            # Full cells are clipped again by the SVG to exact
                            # work-area/exclusion boundaries, including edge tiles.
                            if _mowable(((x+.5)*CELL_MM,(y+.5)*CELL_MM),work,excluded):save(x,y,when)
                previous=current
    result.update(status='ready' if dated else 'needs_time_reference',
                  cells=[dict(x_mm=x*CELL_MM,y_mm=y*CELL_MM,last_visited_at=when)
                         for (x,y),when in sorted(visits.items())])
    return result
