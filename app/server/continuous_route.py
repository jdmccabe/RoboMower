"""Dock-to-dock simulation compiler. All local coordinates are millimetres."""
from collections import defaultdict
from dataclasses import dataclass
import heapq
import math
import struct

import shapely as geo
from shapely.geometry import Point, LineString, Polygon, MultiLineString

# The planned centre envelope has a 5 mm reserve for offset tessellation,
# integer rounding, steering connectors and perimeter finishing.
CLEARANCE = 395
INSET = 400
CUT = 120
TRANSIT, DOCK, CLEANUP, HOME, MISSION, PATH_START, BACKING = 16, 32, 64, 128, 256, 512, 1024
DESCRIPTOR = struct.Struct('<iiiiI')


def xy(point):
    return tuple(round(n) for n in point)


def parts(shape):
    return list(geo.get_parts(shape))


def line_points(line):
    coords = []
    for point in line.coords:
        p = xy(point)
        if not coords or p != coords[-1]:
            coords.append(p)
    return coords


def polygons(features, kind):
    result = []
    for f in features:
        if f['kind'] != kind:
            continue
        if f['shape'] != 'polygon':
            raise ValueError('Unsupported boundary geometry.')
        poly = geo.make_valid(Polygon(f['points']))
        if poly.geom_type not in ('Polygon','MultiPolygon'):
            raise ValueError('Ambiguous boundary geometry.')
        result.append(poly)
    return result


class Domain:
    def __init__(self, yard, area_id):
        features = yard['features']
        if any(f['kind']=='other_boundary' for f in features):
            raise ValueError('The map has an unidentified boundary.')
        selected = [f for f in features if f['kind']=='work_area' and f['id']==area_id]
        if len(selected)!=1 or not yard.get('dock') or not yard.get('entry'):
            raise ValueError('A registered station and one work area are required.')
        self.dock, self.entry = xy(yard['dock']), xy(yard['entry'])
        connector = [f for f in features if f['kind']=='connection' and len(f['points'])==2
                     and any(math.dist(a,self.dock)<=1 and math.dist(b,self.entry)<=1
                             for a,b in (f['points'],f['points'][::-1]))]
        if not connector or self.dock==self.entry:
            raise ValueError('The stored station line does not match the dock and entry.')
        holes = polygons(features,'stay_out')
        self.excluded = geo.union_all(holes)
        self.work = geo.union_all(polygons(selected,'work_area')) - self.excluded
        lawn = geo.union_all(polygons(features,'work_area'))
        self.free = lawn - self.excluded
        self.lane = LineString([self.dock,self.entry])
        if not lawn.covers(self.lane):
            raise ValueError('The docking line leaves the mapped lawn.')
        # A dock is sometimes drawn inside its own exclusion. Model only
        # the verified station rail, never general clearance through it.
        self.dock_overlap_mm = 0.
        for zone in holes:
            if zone.contains(Point(self.dock)):
                cross = zone.intersection(self.lane)
                if cross.geom_type!='LineString' or not cross.covers(Point(self.dock)) or self.dock_overlap_mm:
                    raise ValueError('Ambiguous charging station exclusion.')
                self.dock_overlap_mm = cross.length
            elif self.lane.distance(zone)<CLEARANCE:
                raise ValueError('Another exclusion obstructs the docking line.')
        nav = self.free.buffer(-396.6,quad_segs=24)
        self.nav = next((p for p in parts(nav) if p.contains(Point(self.entry))),None)
        if self.nav is None:
            raise ValueError('Docking entry lacks clearance in the saved work areas.')
        centres = self.work.buffer(-INSET,quad_segs=16)
        self.core = geo.union_all([p for p in parts(centres) if self.nav.covers(p)])
        if self.core.is_empty:
            raise ValueError('No part of this work area is reachable with the modeled clearance.')
        self.target = self.core.buffer(CUT,quad_segs=16)
        self.disconnected = (centres.buffer(CUT,quad_segs=16)-self.target).area
        geo.prepare(self.nav)
        geo.prepare(self.work)
        geo.prepare(self.free)


class Navigator:
    """Constrained triangle adjacency with collision-checked shortcuts."""
    def __init__(self, domain, surface=None):
        self.nav = domain.nav if surface is None else surface
        self.cache = {}
        triangles = parts(geo.constrained_delaunay_triangles(self.nav))
        self.tree = geo.STRtree(triangles)
        self.edges = defaultdict(list)
        self.centres = [tuple(t.centroid.coords[0]) for t in triangles]
        shared = {}
        for i,triangle in enumerate(triangles):
            ring = list(triangle.exterior.coords)
            for a,b in zip(ring,ring[1:]):
                key = tuple(sorted((a,b)))
                if key not in shared:
                    shared[key] = i
                    continue
                j = shared.pop(key)
                mid = ((a[0]+b[0])/2,(a[1]+b[1])/2)
                cost = math.dist(self.centres[i],self.centres[j])
                self.edges[i].append((j,cost,mid))
                self.edges[j].append((i,cost,mid))

    def locate(self, p):
        matches = self.tree.query(Point(p),predicate='intersects')
        if not len(matches):
            raise ValueError('A pass endpoint lies outside the connected navigation surface.')
        return int(min(matches))

    def path(self, a, b):
        if a==b:
            return [a]
        if self.nav.covers(LineString([a,b])):
            return [a,b]
        if (b,a) in self.cache:
            return self.cache[b,a][::-1]
        start,end = self.locate(a),self.locate(b)
        costs = {start:0}
        back = {}
        queue = [(0,0,start)]
        while queue:
            _,cost,i = heapq.heappop(queue)
            if cost!=costs[i]:
                continue
            if i==end:
                break
            for j,weight,mid in self.edges[i]:
                candidate = cost+weight
                if candidate < costs.get(j,math.inf):
                    costs[j] = candidate
                    back[j] = i,mid
                    heapq.heappush(queue,(candidate+math.dist(self.centres[j],self.centres[end]),candidate,j))
        else:
            raise ValueError('No continuous path between passes.')
        portals = [b]
        while end!=start:
            end,mid = back[end]
            portals.append(mid)
        portals.append(a)
        portals.reverse()
        # Look ahead along the corridor. Every retained chord stays in the
        # inset. Quantised execution is checked separately against the map.
        result = [a]
        i = 0
        while i<len(portals)-1:
            j = i+1
            for k in range(i+2,len(portals)):
                if not self.nav.covers(LineString([portals[i],portals[k]])):
                    break
                j = k
            if xy(portals[j])!=result[-1]:
                result.append(xy(portals[j]))
            i = j
        self.cache[a,b] = result
        return result


def order(lines, origin, emulator):
    """ARM chooses direction and sequence within each bounded group."""
    if not lines:
        return []
    data = bytearray(struct.pack('<ii',*origin))
    for i,points in enumerate(lines):
        data.extend(DESCRIPTOR.pack(*points[0],*points[-1],i))
    reply = emulator(bytes(data), order=True)
    if len(reply)!=len(data)-8:
        raise ValueError('Incomplete pass order.')
    seen = set()
    plan = []
    for *ends,word in DESCRIPTOR.iter_unpack(reply):
        index = word & 0x7fffffff
        if index>=len(lines) or index in seen:
            raise ValueError('Invalid pass permutation.')
        line = lines[index]
        if ends!=[*line[0],*line[-1]]:
            raise ValueError('Changed pass endpoints.')
        plan.append(line[::-1] if word>>31 else line)
        seen.add(index)
    return plan


def sweep(lines, radius=CUT):
    return geo.buffer(lines,radius,quad_segs=16)


def validated_lines(domain,runs):
    # Preserve fitted turns. Isolated islands get no mowing credit.
    primary = []
    isolated = 0
    for run in runs:
        if len(run)<2 or all(pt==run[0] for pt in run):
            raise ValueError('A pass needs two distinct points.')
        if any(max(abs(x),abs(y))>10000000 for x,y in run):
            raise ValueError('Position outside simulator limits.')
        line = LineString(run)
        if not domain.work.covers(line) or line.distance(domain.work.boundary)<397:
            raise ValueError('A planned pass is too close to a boundary.')
        if domain.nav.covers(line):
            primary.append(line)
        elif domain.nav.disjoint(line):
            isolated += 1
        else:
            raise ValueError('A planned pass leaves the navigable surface.')

    return primary,isolated


def passes(domain, runs):
    primary,isolated = validated_lines(domain,runs)
    # A perimeter pass covers the outer strip and the edges of exclusions.
    # The 1.9 mm finishing offset covers rounding error on the 400 mm inset.
    perimeter = parts(domain.core.buffer(1.9,quad_segs=4).boundary)
    rings = [line_points(line) for line in perimeter if line.length>2]
    perimeter = [LineString(ring) for ring in rings if len(ring)>1]
    before = geo.union_all(sweep(primary+perimeter,119))
    gaps = domain.target-before
    repairs = []
    if not gaps.is_empty:
        left,bottom,right,top = domain.core.bounds
        if right-left > 2000000:
            raise ValueError('Map exceeds the finishing grid budget.')
        grid = MultiLineString([[(x,bottom-1),(x,top+1)]
                                for x in range(math.floor(left),math.ceil(right)+1,200)])
        # Every interior point projects at most 100 mm onto a scan line.
        # Cut only the intervals near remaining gaps.
        pieces = grid.intersection(domain.core).intersection(gaps.buffer(104,quad_segs=4))
        for line in parts(pieces):
            if line.geom_type=='LineString' and line.length>=1:
                repairs.append(line)
        repairs.sort(key=lambda line:line.bounds)
    extra = [line_points(line) for line in perimeter+repairs]
    return [line_points(line) for line in primary], [line for line in extra if len(line)>1], isolated


@dataclass
class Plan:
    domain: Domain
    paths: list
    isolated: int
    cleanup: int
    prior: object = None
    detours: dict | None = None


def compile_route(yard, trial, emulator):
    if sum(len(run) for run in trial.runs)>120000:
        raise ValueError('Too many waypoints. Increase spacing.')
    domain = Domain(yard,trial.area)
    primary, extra, isolated = passes(domain,trial.runs)
    nav = Navigator(domain)
    pos = domain.entry
    paths = [(TRANSIT|DOCK,[domain.dock,pos])]
    for lines,mode in ((primary,0),(extra,CLEANUP)):
        for line in order(lines,pos,emulator):
            if pos!=line[0]:
                paths.append((TRANSIT,nav.path(pos,line[0])))
            paths.append((mode,line))
            pos = line[-1]
    if pos!=domain.entry:
        paths.append((TRANSIT|HOME,nav.path(pos,domain.entry)))
    paths.append((TRANSIT|HOME|DOCK,[domain.entry,domain.dock]))
    return Plan(domain,paths,isolated,len(extra))


def measure(mission, legs, completed=None):
    """Audit rounded ARM motion, including the intermediate grid crossings."""
    domain = mission.domain
    paths = []
    prior = domain.dock
    for i,leg in enumerate(legs):
        flags = leg[-1]
        if leg[:2]!=prior or bool(flags & 1)!=(i==0) or not flags & MISSION:
            raise ValueError('Discontinuous mission trace.')
        if flags & PATH_START:
            paths.append((flags,[prior]))
        if not paths or (flags ^ paths[-1][0]) & (TRANSIT|CLEANUP|DOCK|HOME|BACKING):
            raise ValueError('Unexpected motion phase.')
        prior = leg[2:4]
        paths[-1][1].append(prior)
    if prior!=domain.dock or len(paths)!=len(mission.paths):
        raise ValueError('Incomplete station return.')
    cut, travel = [], []
    for i,(flags,points) in enumerate(paths):
        line = LineString(points)
        expected_mode,expected_points = mission.paths[i]
        if ((flags & (TRANSIT|DOCK|CLEANUP|HOME|BACKING)) != expected_mode
                or points[0]!=expected_points[0] or points[-1]!=expected_points[-1]):
            raise ValueError('Unexpected path endpoints or mode.')
        if flags & DOCK:
            if (i not in (0,len(paths)-1) or not flags & TRANSIT
                    or line.hausdorff_distance(domain.lane)>1
                    or abs(line.length-domain.lane.length)>1):
                raise ValueError('Unregistered station crossing.')
        elif flags & TRANSIT:
            if flags & BACKING and line.length>1501:
                raise ValueError('Backing exceeds the transfer limit.')
            travel.append(line)
        else:
            cut.append(line)
    if not cut:
        raise ValueError('No cutting passes.')
    for lines,allowed in ((cut,domain.work),(travel,domain.free)):
        if lines and (not geo.covers(allowed,lines).all()
                      or geo.dwithin(allowed.boundary,lines,CLEARANCE-1e-6).any()):
            raise ValueError('Executed path violates boundary clearance.')
    # Validate the full proposed path above, but award credit only for
    # the prefix reached on the simulated ground.
    returned=completed is None or completed==len(legs)
    if not returned:
        paths=[]
        for leg in legs[:completed]:
            if leg[-1] & PATH_START:
                paths.append((leg[-1],[leg[:2]]))
            paths[-1][1].append(leg[2:4])
        cut=[LineString(points) for flags,points in paths if not flags & TRANSIT]
    swept = geo.union_all(sweep(cut))
    goal = domain.target
    overlap = 0
    if mission.prior is not None:
        goal = goal-mission.prior
        overlap = swept.intersection(mission.prior).area
    missed = goal-swept
    if returned and mission.detours is not None:
        # Display only. Numerical coverage always uses the original polygons.
        outline=missed.simplify(4,preserve_topology=True)
        mission.detours['deferred']=[line_points(ring) for poly in parts(outline)
                                     if poly.geom_type=='Polygon'
                                     for ring in (poly.exterior,*poly.interiors)]
    # Integrate a disk moving along each continuous blade-on stroke. Each
    # extra crossing counts again. Do not count a cap per grid split.
    length = sum(line.length for line in cut)
    strokes = sum(not flags & TRANSIT and bool(paths[i-1][0] & TRANSIT)
                  for i,(flags,_) in enumerate(paths))
    repeated = length*CUT*2+math.pi*CUT**2*strokes-swept.area
    return dict(returned=returned,passes=len(cut),cleanup_passes=sum(bool(f & CLEANUP) for f,_ in paths),
                isolated_passes=mission.isolated,dock_overlap_mm=round(domain.dock_overlap_mm),
                saved_m2=(domain.target.area-goal.area)/1e6,recut_m2=overlap/1e6,
                reachable_m2=domain.target.area/1e6,missed_m2=missed.area/1e6,
                inaccessible_m2=(domain.work.area-domain.target.area)/1e6,
                disconnected_m2=domain.disconnected/1e6,repeated_m2=(max(0,repeated)+overlap)/1e6)
