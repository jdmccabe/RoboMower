"""Terrain-aware geometry for the PC simulator. Keep the original coverage target."""
import math

import shapely as g
from shapely.geometry import LineString, Point

from . import traction
from .continuous_route import DOCK, TRANSIT, BACKING, line_points, parts, xy
from .map_grid import CELL_MM


def restrictions(surface,mu):
    # Travelling in either direction must be possible because ARM can
    # reverse a pass. Evaluate uphill and the worst cross-slope pivot.
    uphill=(surface[1] or 0)*10+1800
    drive=traction.demand(traction.load(surface,uphill),50)>.98*mu
    pivot=traction.demand(traction.load(surface,uphill,1800),120,1800)>.98*mu
    return drive,drive or pivot


def zones(domain,terrain,t):
    mu=traction.GRIP[t.ground]
    defaults=restrictions((t.unknown_slope,None,'unknown'),mu)
    exceptions=[[],[]]
    tiles=[]
    for (x,y),cell in terrain.items():
        limits=restrictions(traction.surface(cell,t.estimates,t.unknown_slope),mu)
        if limits==defaults:
            continue
        box=g.box(x,y,x+CELL_MM,y+CELL_MM)
        if not domain.nav.intersects(box):
            continue
        for i,limit in enumerate(limits):
            if limit!=defaults[i]:
                exceptions[i].append(box)
        if limits[1]:
            tiles.append([x,y,'blocked' if limits[0] else 'straight'])
    blocks=[]
    for default,boxes in zip(defaults,exceptions):
        mask=g.union_all(boxes)
        blocks.append(domain.nav.envelope-mask if default else mask)
    return blocks[0],blocks[1],tiles


def pieces(lines,room):
    for line in lines:
        shape=LineString(line)
        if room.covers(shape):
            yield line
            continue
        for part in parts(shape.intersection(room)):
            if part.geom_type=='LineString' and len(coords:=line_points(part))>1:
                yield coords


def crossings(mask,blocked,room,core,goal):
    """Run straight across turn-only tiles, with both pivots outside them."""
    through=mask-blocked
    if through.is_empty:
        return
    drive=core-blocked.buffer(6,join_style='mitre')
    # Avoid two sets of overlapping passes wherever one orientation fits.
    for vertical in (True,False):
        added=[]
        for region in parts(through):
            if not region.intersects(goal):
                continue
            x,y,u,v=region.bounds
            low,high=(x,u) if vertical else (y,v)
            for a in range(round(low)+100,round(high),200):
                endpoints=[(a,y-25),(a,v+25)] if vertical else [(x-25,a),(u+25,a)]
                for s in parts(LineString(endpoints).intersection(region)):
                    if s.geom_type!='LineString':
                        continue
                    b,c=xy(s.coords[0]),xy(s.coords[-1])
                    step=(0,18) if vertical else (18,0)
                    p,q=tuple(i-j for i,j in zip(b,step)),tuple(i+j for i,j in zip(c,step))
                    chord=LineString([p,q])
                    if (room.covers(Point(p)) and room.covers(Point(q)) and
                            drive.covers(chord) and chord.intersects(goal)):
                        added.append(chord)
                        yield [p,q]
        if added:
            goal=goal-g.union_all(g.buffer(added,118,quad_segs=16))


def divert(d,main,extra,terrain,t,prior):
    blocked,mask,tiles=zones(d,terrain,t)
    info=dict(tiles=tiles,shifted=[],crossings=0,diversions=0)
    if mask.is_empty or not mask.intersects(d.nav):
        return d.nav,main,extra,info
    # Never move the registered station lane to avoid a hazard.
    nav=next((part for part in parts(d.nav-mask.buffer(5,join_style='mitre'))
              if part.contains(Point(d.entry))),None)
    if nav is None:
        return d.nav,main,extra,info
    g.prepare(nav)
    room=nav-mask.buffer(10,join_style='mitre')
    g.prepare(room)
    primary=list(pieces(main,room))
    finish=list(pieces(extra,room))
    goal=d.target if prior is None else d.target-prior
    boundary=mask.buffer(11,join_style='mitre').boundary.intersection(d.core)
    if prior is not None:
        boundary=boundary.intersection(goal.buffer(123))
    for part in parts(boundary):
        if part.geom_type=='LineString' and len(points:=line_points(part))>1:
            finish.extend(pieces([points],room))
    cross=list(crossings(mask,blocked,room,d.core,goal))
    info['crossings']=len(cross)
    finish.extend(cross)
    if not primary and not finish:
        # No route round the barrier. Retain the normal pre-hazard hold.
        return d.nav,main,extra,info
    return nav,primary,finish,info


def angle(a,b,c):
    return abs((math.degrees(math.atan2(b[1]-a[1],b[0]-a[0])-
                             math.atan2(c[1]-b[1],c[0]-b[0]))+180)%360-180)


def grade(p,grades):
    return grades.get((p[0]//CELL_MM,p[1]//CELL_MM))


def reflect(a,b):
    return (2*a[0]-b[0],2*a[1]-b[1])


def extend(before,transfer,after,nav,grades,info):
    """Move a steep turn onto gentler ground by extending a blade-off link."""
    a,b=transfer[:2]
    c=transfer[2] if len(transfer)>2 else after
    slope=grade(a,grades)
    first_turn=angle(before,a,b)
    if slope is None or slope<10 or first_turn<30:
        return None
    direction=math.atan2(a[1]-before[1],a[0]-before[0])
    old_last=angle(a,b,c)
    original=first_turn+old_last
    best=None
    for reverse in (False,True):
        for offset in (0,-12,12,-24,24):
            theta=direction+math.radians(offset)+(math.pi if reverse else 0)
            dx,dy=math.cos(theta),math.sin(theta)
            for radius in range(60,1501,80):
                p=xy((a[0]+dx*radius,a[1]+dy*radius))
                new=grade(p,grades)
                if p==b or new is None or new>=10 or new>slope-2:
                    continue
                first=angle(before,a,reflect(a,p) if reverse else p)
                second=angle(reflect(p,a) if reverse else a,p,b)
                last=angle(p,b,c)
                added=radius+math.dist(p,b)-math.dist(a,b)
                if (first>=29 or added>1500 or first+second+last>original+36 or
                        (old_last<30 and last>=29.9) or
                        ((grade(b,grades) or 0)>=10 and last>old_last+1)):
                    continue
                cost=added+5*(first+second+last)+8*first+20*new+reverse*radius*.5
                if (best is None or cost<best[0]) and nav.covers(LineString([a,p,b])):
                    best=(cost,p,reverse)
    if best is None:
        return None
    _,p,reverse=best
    info['shifted'].append([*a,*p])
    return p,reverse


def relocate(paths,nav,grades,info):
    """Leave cutting strokes intact. Consider either end of each transfer."""
    result=[]
    info['backouts']=0
    for i,(flags,line) in enumerate(paths):
        if flags & DOCK or not flags & TRANSIT:
            result.append((flags,line))
            continue
        before,after=paths[i-1][1][-2],paths[i+1][1][1]
        a,b=line[0],line[-1]
        if len(line)==2 and math.dist(a,b)<=1500:
            # Reversing a short transfer can completely remove a turnaround.
            left,right=angle(before,a,b),angle(a,b,after)
            if (left>=151 and right>=151 and
                    max(grade(a,grades) or 0,grade(b,grades) or 0)>=10):
                info['backouts']+=1
                result.append((flags|BACKING,line))
                continue
        start=extend(before,line,after,nav,grades,info)
        if start:
            p,reverse=start
            result.append((flags|(BACKING if reverse else 0),[a,p]))
            info['backouts']+=reverse
            line=[p,*line[1:]]
            before=reflect(p,a) if reverse else a
        end=extend(after,line[::-1],before,nav,grades,info)
        if end:
            q,reverse=end
            result.append((flags,[*line[:-1],q]))
            result.append((flags|(BACKING if reverse else 0),[q,b]))
            info['backouts']+=reverse
        else:
            result.append((flags,line))
    return result
