"""Map saved collector tilt as an explicitly uncalibrated planning layer."""
import math
from itertools import groupby
from statistics import median

from .collector_cadence import interval_ms, within_interval
from .map_locations import serial_number
from .onboard_frame import verified_frame, frame_id
from .map_grid import CELL_MM, traversed
from .terrain import direction_for_frame, downhill_bearing, grade, relative_angles


POSITION_ACCURACY_LIMIT_MM = 250
MAX_SAMPLES = 200000


def direction_summary(samples):
    bearings=[p['downhill'] for p in samples if p.get('downhill') is not None]
    if not bearings:return None
    offsets=relative_angles(bearings);spread=max(offsets)-min(offsets)
    if spread>15:return None
    return dict(bearing_deg=round((bearings[0]+median(offsets))%360,1)%360,
                observations=len(bearings),spread_deg=round(spread,1),estimated=True)


class _Polygon(list):
    """Skip distant stay-out zones when replaying many fixes on one map."""
    def __init__(self, points):
        super().__init__(points)
        xs, ys = zip(*points)
        self.bounds = min(xs), min(ys), max(xs), max(ys)


def _inside(point, polygon):
    x, y = point
    if isinstance(polygon, _Polygon):
        left, bottom, right, top = polygon.bounds
        if not (left <= x <= right and bottom <= y <= top):
            return False
    inside = False
    for index, first in enumerate(polygon):
        second = polygon[(index + 1) % len(polygon)]
        if (first[1] > y) != (second[1] > y):
            crossing = (second[0] - first[0]) * (y - first[1]) / (second[1] - first[1]) + first[0]
            if x < crossing:
                inside = not inside
    return inside


def _polygons(site, kind):
    return [_Polygon(feature['points']) for feature in site.get('features', [])
            if feature.get('kind') == kind and feature.get('shape') == 'polygon'
            and isinstance(feature.get('points'), list) and len(feature['points']) >= 3]


def _mowable(point, work_areas, stay_outs):
    return (any(_inside(point, polygon) for polygon in work_areas)
            and not any(_inside(point, polygon) for polygon in stay_outs))


def _map_cells(work_areas, stay_outs):
    if not work_areas:
        return set()
    xs = [point[0] for polygon in work_areas for point in polygon]
    ys = [point[1] for polygon in work_areas for point in polygon]
    result = set()
    for x in range(math.floor(min(xs) / CELL_MM), math.ceil(max(xs) / CELL_MM)):
        for y in range(math.floor(min(ys) / CELL_MM), math.ceil(max(ys) / CELL_MM)):
            center = ((x + 0.5) * CELL_MM, (y + 0.5) * CELL_MM)
            if _mowable(center, work_areas, stay_outs):
                result.add((x, y))
    return result


def _turn(a, b):
    return abs((a - b + 1800) % 3600 - 1800)


def _steady(a, b, nominal=None):
    """Evidence of steady travel, not a direct measurement of acceleration."""
    if (not a or not b or not a['boot'] or a['boot'] != b['boot']
            or a['segment'] != b['segment']):
        return False
    if any(type(row[k]) is not int for row in (a, b)
           for k in ('cycle', 'ms', 'speed', 'heading', 'uncertainty')):
        return False
    dt = b['ms'] - a['ms']
    if b['cycle'] != a['cycle'] + 1 or not within_interval(dt, nominal or (2500 if dt < 3500 else 5000)):
        return False
    if any(not (0 < p['uncertainty'] <= 50 and -1800 <= p['heading'] <= 1800
                and 50 <= p['speed'] <= 1000) for p in (a, b)):
        return False
    if _turn(a['heading'], b['heading']) > 120 or abs(a['speed'] - b['speed']) > 50:
        return False
    distance = math.hypot(b['x'] - a['x'], b['y'] - a['y'])
    predicted = dt * (a['speed'] + b['speed']) / 2000
    return distance > a['accuracy'] + b['accuracy'] and abs(distance - predicted) <= (
        predicted * .25 + a['accuracy'] + b['accuracy'])


def _survey(counts, map_cells, work_areas, stay_outs):
    measured, conflicts, estimates = {}, set(), {}
    for tile, entry in counts.items():
        stable = entry['stable']
        if not stable:
            continue
        slopes = [p['slope'] for p in stable]
        if max(slopes) - min(slopes) > 2:
            conflicts.add(tile)
            continue
        headings = {p['heading'] for p in stable}
        # Require different travel axes, not just a return along the same line.
        cross = any(450 <= _turn(a, b) <= 1350 for a in headings for b in headings)
        quality = 'cross_heading' if cross else 'repeated' if len(slopes) > 1 else 'single'
        measured[tile] = dict(slope_deg=round(median(slopes), 1), quality=quality,
                              observations=len(slopes),downhill=direction_summary(stable))

    def clear_segment(a, b):
        # Axial segments only. Reject any polygon edge contact, even a thin exclusion.
        horizontal = a[1] == b[1]
        def orient(pt):
            return pt if horizontal else (pt[1], pt[0])
        lo, line = orient(a)
        hi, _ = orient(b)
        if not any(_inside(a, poly) and _inside(b, poly) for poly in work_areas):
            return False
        for poly in work_areas + stay_outs:
            for i, pt in enumerate(poly):
                x, y = orient(pt)
                u, v = orient(poly[i - 1])
                if min(y, v) <= line <= max(y, v):
                    if y == v:
                        if max(x, u) >= lo and min(x, u) <= hi:
                            return False
                    elif lo <= x + (line - y) * (u - x) / (v - y) <= hi:
                        return False
        return True

    for x, y in map_cells - counts.keys():
        support = []
        for dx, dy in ((1, 0), (0, 1)):
            pair = [(x - dx, y - dy), (x + dx, y + dy)]
            if all(p in measured for p in pair) and clear_segment(
                    *[((i + .5) * CELL_MM, (j + .5) * CELL_MM) for i, j in pair]):
                support.extend(measured[p]['slope_deg'] for p in pair)
        if support and max(support) - min(support) <= 2:
            estimates[x, y] = dict(slope_deg=round(median(support), 1), quality='estimated',
                                   observations=0)
    cells = [dict(x_mm=x * CELL_MM, y_mm=y * CELL_MM, **value)
             for (x, y), value in sorted({**measured, **estimates}.items())]
    return dict(cells=cells, measured=len(measured), estimated=len(estimates),
                conflicting=len(conflicts), unsteady=len(counts) - len(measured) - len(conflicts),
                gaps=[[x * CELL_MM, y * CELL_MM] for x, y in sorted(map_cells - counts.keys() - estimates.keys())],
                conflicts=[[x * CELL_MM, y * CELL_MM] for x, y in sorted(conflicts)],
                unscreened=[[x * CELL_MM, y * CELL_MM] for x, y in sorted(counts.keys() - measured.keys() - conflicts)])


def _clear_track(a, b, work, exclusions):
    def side(p, q, r):
        return (q[0]-p[0])*(r[1]-p[1]) - (q[1]-p[1])*(r[0]-p[0])
    if not any(_inside(a, poly) and _inside(b, poly) for poly in work):
        return False
    if any(_inside(a, poly) for poly in exclusions):
        return False
    for poly in work + exclusions:
        if isinstance(poly, _Polygon):
            left, bottom, right, top = poly.bounds
            if max(a[0],b[0])<left or min(a[0],b[0])>right or max(a[1],b[1])<bottom or min(a[1],b[1])>top:
                continue
        for i, p in enumerate(poly):
            q = poly[i-1]
            if any(max(a[k],b[k]) < min(p[k],q[k]) or min(a[k],b[k]) > max(p[k],q[k]) for k in (0,1)):
                continue
            if side(a,b,p)*side(a,b,q) <= 0 and side(p,q,a)*side(p,q,b) <= 0:
                return False
    return True


def _supplement(counts, tracks, survey):
    """Separate display evidence. Never promote provisional data to measured."""
    result = []
    def add(tile, rows, quality):
        if not rows:
            return
        centre = median(p['slope'] for p in rows)
        agree = [p for p in rows if abs(p['slope'] - centre) <= 1]
        if len(agree) < len(rows):
            if len(agree) < 3 or 3 * len(agree) < 2 * len(rows):
                return
            quality = 'consensus' if quality != 'track' else quality
        result.append(dict(x_mm=tile[0]*CELL_MM, y_mm=tile[1]*CELL_MM,
                           quality=quality, slope_deg=round(median(p['slope'] for p in agree), 1),
                           observations=len(agree) if quality != 'track' else 0,
                           downhill=direction_summary(agree)))
    for x, y in survey['unscreened'] + survey['conflicts']:
        tile = x//CELL_MM, y//CELL_MM
        entry = counts[tile]
        add(tile, entry['stable'] or entry['directions'], 'provisional')
    for x, y in survey['gaps']:
        tile = x//CELL_MM, y//CELL_MM
        add(tile, tracks.get(tile), 'track')
    return result


def _timed_samples(rows):
    def identity(row):
        return row[0].get('segment'), row[0].get('boot_identity')
    for _, group in groupby(rows, key=identity):
        samples = [sample for sample, _ in group]
        nominal = interval_ms(samples)
        for sample in samples:
            yield sample, nominal


def view(snapshot, site, registration, collector_store, calibration=None):
    mower = snapshot['mower']
    mower_id = mower['id']
    serial = serial_number(mower.get('serial_number'))
    result = {
        'status': 'needs_registration', 'mower_id': mower_id,
        'map_sha256': site.get('source_sha256') if site else None,
        'source': 'authenticated_native_wifi', 'cell_size_mm': CELL_MM,
        'cells': [], 'samples_used': 0, 'coverage': {'map_cells': 0, 'covered_cells': 0, 'percent': 0.0},
        'terrain_qualified': False, 'absolute_time_qualified': False, 'cutting_credit': False,
        'downhill_direction_available': False, 'position_accuracy_limit_mm': POSITION_ACCURACY_LIMIT_MM,
        'time_note': 'Collector sample clocks are boot-relative; file receipt time is not a sample timestamp.',
        'note': 'Historical mower-reported incline is for planning only; chassis dynamics and sensor angle calibration remain unverified.',
    }
    if serial is None or not site or not registration:
        return result
    frame = verified_frame(snapshot, site, registration)
    if frame is None:
        return result
    direction=direction_for_frame(calibration,frame)

    work_areas = _polygons(site, 'work_area')
    stay_outs = _polygons(site, 'stay_out')
    map_cells = _map_cells(work_areas, stay_outs)
    counts = {}
    tracks = {}
    accepted = 0
    rejected_origin = 0
    rows = collector_store.terrain_samples(mower_id, serial, MAX_SAMPLES)
    previous = None
    for sample, nominal in _timed_samples(rows):
        prior, previous = previous, None
        if sample.get('complete') is not True:
            continue
        readings = sample.get('readings')
        if not isinstance(readings, dict):
            continue
        position = readings.get('position')
        origin = readings.get('origin')
        if not isinstance(position, dict) or not isinstance(origin, dict):
            continue
        try:
            if frame_id(origin['latitude_e7'], origin['longitude_e7']) != frame:
                rejected_origin += 1
                continue
        except (KeyError, ValueError, TypeError):
            rejected_origin += 1
            continue

        flags = ('ready', 'reliable', 'trusted', 'sensor_ok')
        if any((readings.get(name) or {}).get('value') != 1 for name in flags):
            continue
        if (readings.get('error') or {}).get('value') != 0:
            continue
        if (readings.get('state') or {}).get('value') not in (2, 5, 6):
            continue
        accuracy = position.get('accuracy_xy_mm')
        x, y = position.get('x_mm'), position.get('y_mm')
        slope = (readings.get('slope') or {}).get('tenths')
        if (type(accuracy) is not int or not 0 < accuracy <= POSITION_ACCURACY_LIMIT_MM
            or type(x) is not int or type(y) is not int or type(slope) is not int):
            continue
        slope_deg = abs(slope / 10)
        if not math.isfinite(slope_deg) or slope_deg > 45:
            continue
        low = ((x - accuracy) // CELL_MM, (y - accuracy) // CELL_MM)
        high = ((x + accuracy) // CELL_MM, (y + accuracy) // CELL_MM)
        current = dict(boot=sample.get('boot_identity'), segment=sample.get('segment'),
                       cycle=sample.get('cycle'), ms=sample.get('ms_raw'),
                       speed=(readings.get('motion') or {}).get('speed_mm_s'), x=x, y=y, accuracy=accuracy,
                       heading=position.get('heading_tenths'), uncertainty=position.get('accuracy_heading_tenths'),
                       slope=slope_deg, tile=low if low == high and low in map_cells else None)
        current['downhill']=None
        orientation=readings.get('orientation') or {}
        roll,pitch=orientation.get('roll_tenths'),orientation.get('pitch_tenths')
        if (direction and 3<=slope_deg<=calibration['reference_deg']+1.5
            and all(type(v) is int for v in (roll,pitch,current['heading'],current['uncertainty']))
            and max(abs(roll),abs(pitch))<=450 and 0<current['uncertainty']<=50):
            components=grade((roll/10,pitch/10),calibration['zero_deg'])
            calibrated_slope=math.degrees(math.atan(calibration['scale']*math.hypot(*components)))
            if abs(calibrated_slope-slope_deg)<=2:
                current['downhill']=downhill_bearing(current['heading']/10,components,direction)
        previous = current
        steady = _steady(prior, current, nominal)
        # A fix can straddle a grid line, or a 2.5 s interval can skip
        # a tile. Interpolate only agreeing, adjacent steady fixes within
        # the same work area and entirely clear of exclusion boundaries.
        if steady and abs(prior['slope']-slope_deg) <= 2:
            start, end = (prior['x'], prior['y']), (x, y)
            crossed = {(i,j) for i,j,_ in traversed(dict(prior,when=0),dict(current,when=1))
                       if (i,j) in map_cells and (i,j) not in (prior['tile'],current['tile'])}
            if crossed and _clear_track(start, end, work_areas, stay_outs):
                direction_pair = direction_summary([prior,current]) if all(
                    p['downhill'] is not None for p in (prior,current)) else None
                for tile in crossed:
                    tracks.setdefault(tile, []).append(dict(slope=(prior['slope']+slope_deg)/2,
                        downhill=direction_pair['bearing_deg'] if direction_pair else None))
        if steady and prior['tile'] is not None and not prior.get('used'):
            counts[prior['tile']]['stable'].append(prior)
        if current['tile'] is None:
            continue
        # Only collector fields sampled in the same native record are paired.
        tile = low
        entry = counts.setdefault(tile, {'slopes': [], 'stable': [], 'directions':[], 'max_accuracy_mm': 0})
        if steady:
            entry['stable'].append(current)
            current['used'] = True
        entry['slopes'].append(slope_deg)
        entry['directions'].append(current)
        entry['max_accuracy_mm'] = max(entry['max_accuracy_mm'], accuracy)
        accepted += 1

    cells = []
    for (x, y), entry in sorted(counts.items()):
        slopes = entry['slopes']
        spread = max(slopes) - min(slopes)
        quality = 'conflicting' if spread > 2 else 'repeated' if len(slopes) > 1 else 'single'
        cells.append({
            'x_mm': x * CELL_MM, 'y_mm': y * CELL_MM,
            'slope_deg': None if quality == 'conflicting' else round(median(slopes), 1),
            'observations': len(slopes), 'spread_deg': round(spread, 1),
            'max_accuracy_mm': entry['max_accuracy_mm'], 'quality': quality,
            'downhill':direction_summary(entry['directions']) if quality!='conflicting' else None,
        })
    survey = _survey(counts, map_cells, work_areas, stay_outs)
    survey['supplement'] = _supplement(counts, tracks, survey)
    direct = {(c['x_mm'] // CELL_MM, c['y_mm'] // CELL_MM) for c in survey['cells']
              if c['quality'] != 'estimated'}
    survey['areas'] = []
    for feature in site['features']:
        if feature.get('kind') != 'work_area' or feature.get('shape') != 'polygon':
            continue
        area = {p for p in map_cells if _inside(((p[0]+.5)*CELL_MM, (p[1]+.5)*CELL_MM), feature['points'])}
        if area:
            survey['areas'].append(dict(label=feature.get('label') or 'Unnamed area', total=len(area),
                                        measured=len(area & direct), missing=len(area - counts.keys())))
    result.update(
        status='ready', cells=cells, samples_used=accepted,
        survey=survey,
        coverage={'map_cells': len(map_cells), 'covered_cells': len(counts),
                  'percent': round(100 * len(counts) / len(map_cells), 1) if map_cells else 0.0},
        rejected_origin_samples=rejected_origin,
        downhill_direction_available=any(c.get('downhill') for c in survey['cells']),
        direction_source=direction.get('source','owner_bearing') if direction else None,
    )
    return result
