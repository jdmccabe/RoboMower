"""Display recorded blade activity and faults without inventing cut timestamps."""
import math

from .collector_terrain import _mowable, _polygons
from .map_locations import serial_number
from .onboard_frame import frame_id, verified_frame


CELL_MM = 250
FAULT_CATEGORIES = {9: 'trapped', 16: 'dock', 148: 'collision',
                    93: 'position', 111: 'position', 14: 'lift', 15: 'lift'}


def view(snapshot, site, registration, store):
    frame = verified_frame(snapshot, site, registration)
    result = dict(status='ready' if frame else 'needs_registration', cells=[], incidents=[],
                  cell_size_mm=CELL_MM, sample_count=0, absolute_time_qualified=False,
                  cutting_credit=False, source='authenticated_native_wifi',
                  note='Blade-on sample locations only. Gaps remain unknown; times are PC receipt times, not last-cut dates.')
    if frame is None:
        return result
    mower = snapshot['mower']
    areas, exclusions = _polygons(site, 'work_area'), _polygons(site, 'stay_out')
    cells, incidents, previous = {}, [], None
    for sample, received_at in store.terrain_samples(mower['id'], serial_number(mower.get('serial_number'))):
        r = sample.get('readings') or {}
        origin, position = r.get('origin') or {}, r.get('position') or {}
        try:
            if frame_id(origin['latitude_e7'], origin['longitude_e7']) != frame:
                previous = None
                continue
        except (KeyError, ValueError, TypeError):
            previous = None
            continue
        x, y, accuracy = (position.get(k) for k in ('x_mm', 'y_mm', 'accuracy_xy_mm'))
        valid = (sample.get('complete') is True and all(type(v) is int for v in (x, y, accuracy))
                 and 0 < accuracy <= 250 and all((r.get(k) or {}).get('value') == 1
                                                for k in ('ready', 'reliable', 'trusted')))
        point = [x, y] if valid else None
        code = (r.get('error') or {}).get('value')
        identity = (sample.get('segment'), tuple(sample.get('boot_identity') or []))
        cycle = sample.get('cycle')
        if type(code) is int and code > 0:
            continuous = (previous is not None and previous[0] == identity and previous[1] == code
                          and type(cycle) is int and cycle == previous[2] + 1)
            if continuous:
                event = incidents[-1]
                event['last_received_at'] = max(event['last_received_at'], received_at)
                if event['point'] is None and point is not None:
                    event['point'] = point
            else:
                event = dict(id='wifi-' + str(len(incidents)) + '-' + str(cycle), code=code,
                             category=FAULT_CATEGORIES.get(code, 'other'), point=point,
                             first_received_at=received_at, last_received_at=received_at,
                             source='onboard_wifi', accuracy_mm=accuracy if point else None)
                incidents.append(event)
            previous = (identity, code, cycle) if type(cycle) is int else None
            continue
        previous = None
        if (not valid or code != 0 or (r.get('state') or {}).get('value') != 6
            or (r.get('activity') or {}).get('value') != 3
            or (r.get('blade_state') or {}).get('running_state') != 2
            or not _mowable(point, areas, exclusions)):
            continue
        rpm = (r.get('blade') or {}).get('measured_rpm')
        speed = (r.get('motion') or {}).get('speed_mm_s')
        if type(rpm) is not int or rpm <= 0 or type(speed) is not int or not 0 <= speed <= 1500:
            continue
        tile = (math.floor(x / CELL_MM), math.floor(y / CELL_MM))
        cell = cells.setdefault(tile, dict(x_mm=x, y_mm=y, observations=0, last_received_at=received_at))
        cell['observations'] += 1
        if received_at >= cell['last_received_at']:
            cell.update(x_mm=x, y_mm=y, last_received_at=received_at)
        result['sample_count'] += 1
    result.update(cells=list(cells.values()), incidents=incidents[-1000:])
    return result
