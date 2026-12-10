"""Map saved collector tilt as an explicitly uncalibrated planning layer."""
import math
from statistics import median

from .map_locations import serial_number
from .onboard_frame import verified_frame, frame_id


CELL_MM = 1000
POSITION_ACCURACY_LIMIT_MM = 250
MAX_SAMPLES = 200000


def _inside(point, polygon):
    x, y = point
    inside = False
    for index, first in enumerate(polygon):
        second = polygon[(index + 1) % len(polygon)]
        if (first[1] > y) != (second[1] > y):
            crossing = (second[0] - first[0]) * (y - first[1]) / (second[1] - first[1]) + first[0]
            if x < crossing:
                inside = not inside
    return inside


def _polygons(site, kind):
    return [feature['points'] for feature in site.get('features', [])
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


def view(snapshot, site, registration, collector_store):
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

    work_areas = _polygons(site, 'work_area')
    stay_outs = _polygons(site, 'stay_out')
    map_cells = _map_cells(work_areas, stay_outs)
    counts = {}
    accepted = 0
    rejected_origin = 0
    rows = collector_store.terrain_samples(mower_id, serial, MAX_SAMPLES)
    for sample, _received_at in rows:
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
        if low != high or low not in map_cells:
            continue
        # Only collector fields sampled in the same native record are paired.
        tile = low
        entry = counts.setdefault(tile, {'slopes': [], 'max_accuracy_mm': 0})
        entry['slopes'].append(slope_deg)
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
        })
    result.update(
        status='ready', cells=cells, samples_used=accepted,
        coverage={'map_cells': len(map_cells), 'covered_cells': len(counts),
                  'percent': round(100 * len(counts) / len(map_cells), 1) if map_cells else 0.0},
        rejected_origin_samples=rejected_origin,
    )
    return result

