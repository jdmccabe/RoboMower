"""PC geometry preparation for the shared route controller. Distances in mm."""
import math
import struct
import shapely as g
from shapely.geometry import LineString, MultiLineString

from . import detours
from .map_grid import CELL_MM, split_leg
from .continuous_route import (parts, line_points, sweep, CUT, TRANSIT, HOME, DOCK,
                               CLEANUP, Plan, Navigator, validated_lines)

# Reserve for polygonal arcs, integer endpoints and rounding at terrain crossings.
RADIUS = CUT-1.5
STEEP = 10


def close_gaps(domain,gaps):
    """Fit a single short chord to narrow holes, grid only the larger remnants."""
    if gaps.is_empty:
        return []
    holes = parts(gaps)
    repairs = []
    large = []
    for hole,box in zip(holes,g.oriented_envelope(holes)):
        if box.geom_type!='Polygon':
            continue
        a,b,c = list(box.exterior.coords)[:3]
        length,width = math.dist(a,b),math.dist(b,c)
        if length<width:
            a,c=c,a
            length,width=width,length
        if width<=231:
            trim = min(length/2-1,math.sqrt(RADIUS**2-(width/2)**2)-1)
            pts = [(a[i]+(c[i]-b[i])/2) for i in range(2)]
            line = LineString([tuple(pts[i]+u*(b[i]-a[i])/length for i in range(2))
                               for u in (trim,length-trim)])
            if domain.core.covers(line):
                repairs.append(line)
                continue
        large.append(hole)
    if large:
        left,bottom,right,top = domain.core.bounds
        if right-left>2000000:
            raise ValueError('Finishing grid too large.')
        grid = MultiLineString([[(x,bottom-1),(x,top+1)]
                                for x in range(math.floor(left),math.ceil(right)+1,200)])
        pieces = grid.intersection(domain.core).intersection(g.union_all(large).buffer(104,quad_segs=4))
        repairs.extend(l for l in parts(pieces) if l.geom_type=='LineString' and l.length>=1)
    return repairs


def optimized_lines(d,t,prior=None):
    rings = parts(d.core.buffer(1.9,quad_segs=4).boundary)
    main,isolated=validated_lines(d,t.runs)
    if t.pattern=='contours':
        if any(points[0]!=points[-1] for points in t.runs):
            raise ValueError('Expected a closed contour.')
        # The finishing ring covers the same outer pass.
        main=[line for line in main if not g.dwithin(line,d.core.boundary,20)]
    goal = d.target
    lines = main+rings
    if prior is not None:
        goal = goal-prior
        if goal.is_empty:
            return [],[],isolated
        # Stay below cutter radius so an already completed centreline
        # beside a narrow uncut strip is not scheduled a second time.
        need = goal.buffer(116,quad_segs=8)
        lines = [l for l in g.get_parts(g.intersection(main,need)) if l.geom_type=='LineString']
        # A newly exposed outer sliver may only be reachable from the rim.
        # Include disk radius and rounding reserve on that edge only.
        rim_need = goal.buffer(CUT+3,quad_segs=16)
        lines.extend(l for l in g.get_parts(g.intersection(rings,rim_need))
                     if l.geom_type=='LineString')
    primary = [p for l in lines if len(p:=line_points(l))>1]
    before=g.union_all(sweep([LineString(l) for l in primary],RADIUS))
    repairs=close_gaps(d,goal-before)
    extra=[p for l in repairs if len(p:=line_points(l))>1]
    return primary,extra,isolated


def spatial_key(line):
    """Keep each bounded ARM batch local with Morton order."""
    def spread(x):
        x = (x//25+32768)&0xffff
        for mask,n in [(0xff00ff,8),(0xf0f0f0f,4),(0x33333333,2),(0x55555555,1)]:
            x = (x|x<<n)&mask
        return x
    x,y = line[0]
    return spread(x)+2*spread(y)


def heading(a,b):
    return round(math.degrees(math.atan2(b[0]-a[0],b[1]-a[1])))


def terrain_grades(yard,estimates):
    return {(c['x_mm']//CELL_MM,c['y_mm']//CELL_MM):c['slope_deg'] for c in yard['tiles']
            if c['slope_deg'] is not None and (estimates or c['quality'] not in
                    ('estimated','consensus','provisional','track'))}


CANDIDATE = struct.Struct('<iiiiIhhBBH')


def rank_passes(d,main,extra,grades,emulator,ages):
    def grade(pt):
        return int(grades.get((pt[0]//CELL_MM,pt[1]//CELL_MM),255))
    def record(line,mode):
        # Use the flattest known point for entering and leaving a closed ring.
        if line[0]==line[-1]:
            i=min(range(len(line)-1),key=lambda i:grade(line[i]) if grade(line[i])!=255 else 9)
            line=line[i:-1]+line[:i+1]
        return (urgency(line,ages),spatial_key(line),mode,line)
    items = [record(line,0) for line in main]+[record(line,CLEANUP) for line in extra]
    # Preserve never-cut and the oldest dated pass first. Group the remaining
    # passes by age so second-scale differences cannot force cross-yard trips.
    first = min((stamp for stamp,*_ in items if stamp),default=0)
    def band(stamp):
        if not stamp:
            return 0
        return 1 if stamp==first else 2+(stamp-first)//14_400_000
    items = [(band(stamp),key,mode,line) for stamp,key,mode,line in items]
    items.sort(key=lambda r:r[:2])
    ranks = {stamp:i for i,stamp in enumerate(sorted({r[0] for r in items}))}
    if not 0<len(items)<=16000:
        raise ValueError('No work remaining or too many passes for a trial.')
    data = bytearray(struct.pack('<iihBB',*d.entry,heading(d.dock,d.entry),grade(d.entry),0))
    for i,(stamp,_,mode,line) in enumerate(items):
        data.extend(CANDIDATE.pack(*line[0],*line[-1],i,heading(*line[:2]),heading(*line[-2:]),
                                   grade(line[0]),grade(line[-1]),ranks[stamp]))
    reply=emulator(bytes(data),order='rank')
    if len(reply)!=len(data)-12:
        raise ValueError('Incomplete ARM route order.')
    seen=set()
    for i,row in enumerate(CANDIDATE.iter_unpack(reply)):
        idx=row[4]&0x7fffffff
        if idx>=len(items) or idx in seen or items[idx][0]!=items[i][0]:
            raise ValueError('Invalid ARM pass order or age priority.')
        seen.add(idx)
        _,_,mode,line=items[idx]
        if row[:4]!=(*line[0],*line[-1]):
            raise ValueError('ARM pass endpoints changed.')
        yield mode,line[::-1] if row[4]>>31 else line


def urgency(line,ages):
    if not ages:
        return 0
    # Evaluate long chords through every crossed tile, not just their ends.
    oldest=math.inf
    for a,b in zip(line,line[1:]):
        for (x,y),(u,v) in split_leg(a,b):
            oldest=min(oldest,ages.get(((x+u)//(2*CELL_MM),(y+v)//(2*CELL_MM)),0))
            if oldest==0:
                return 0
    return oldest


def optimize(d,t,yard,emulator,prior=None,ages=None,terrain=None):
    main,extra,isolated=optimized_lines(d,t,prior)
    if not main and not extra:
        if prior is not None and (d.target-prior).is_empty:
            return None
        raise ValueError('No cutting passes for the remaining grass.')
    surface=d.nav
    info=None
    if t.detours and t.grip_control and t.ground!='ideal':
        surface,main,extra,info=detours.divert(d,main,extra,terrain,t,prior)
    nav=Navigator(d,surface)
    pos=d.entry
    paths=[(TRANSIT|DOCK,[d.dock,pos])]
    grades=terrain_grades(yard,t.estimates)
    for mode,line in rank_passes(d,main,extra,grades,emulator,ages):
        if line[0]!=pos:
            paths.append((TRANSIT,nav.path(pos,line[0])))
        paths.append((mode,line))
        pos=line[-1]
    if pos!=d.entry:
        paths.append((TRANSIT|HOME,nav.path(pos,d.entry)))
    paths.append((TRANSIT|HOME|DOCK,[d.entry,d.dock]))
    if info is not None:
        if surface is not d.nav:
            info['diversions']=sum(bool(flags & TRANSIT and not flags & DOCK)
                                   and not surface.covers(LineString([line[0],line[-1]]))
                                   and d.nav.covers(LineString([line[0],line[-1]]))
                                   for flags,line in paths)
        paths=detours.relocate(paths,surface,grades,info)
    return Plan(d,paths,isolated,len(extra),prior,info)
