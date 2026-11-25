"""Rebuild last-cut history from checked cutter observations in a stable EPOS frame."""
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import date
import math

from .map_locations import VERSION, serial_number, timestamp
from .native_telemetry import SCHEMA_SHA256, capture_matches_mower, number, registered_capture
from .onboard_frame import verified_frame
from .validation import fingerprint


CELL_MM = 250
SUBCELL_MM = 50
CELLS_PER_SIDE = CELL_MM//SUBCELL_MM
MODEL = 'sampled-cutting-footprint-v1'
CALIBRATION_KIND = 'cutting-coverage-calibration'
MAX_COMPARISON_CAPTURES = 5000
MAX_COMPARISON_SQUARES = 250_000


def footprint(x, y, radius):
    """Yield fine-grid indices for squares entirely inside the eroded disc."""
    if radius <= 0:
        return
    for row in range(math.floor((y-radius)/SUBCELL_MM),math.floor((y+radius)/SUBCELL_MM)+1):
        low_y = row*SUBCELL_MM
        far_y = max(abs(low_y-y),abs(low_y+SUBCELL_MM-y))
        for column in range(math.floor((x-radius)/SUBCELL_MM),math.floor((x+radius)/SUBCELL_MM)+1):
            low_x = column*SUBCELL_MM
            far_x = max(abs(low_x-x),abs(low_x+SUBCELL_MM-x))
            if far_x*far_x+far_y*far_y <= radius*radius:
                yield column,row


@dataclass(frozen=True)
class CutObservation:
    x: int
    y: int
    rpm: int
    speed_mm_s: int
    read_span_ms: float
    accuracy_mm: int
    observed_ms: int

    def radius(self, width_mm, margin_mm):
        return width_mm/2 - self.accuracy_mm - margin_mm


def cutting_observations(payload):
    decoded, record = payload['decoded'], payload['record']
    for sample, raw in zip(decoded['samples'],record['samples'],strict=True):
        if (sample['state']['state'] != 6 or sample['state']['activity'] != 3
            or not sample['blade']['feedback_running'] or not sample['quality']['position_available']
            or not sample['quality']['within_pairing_window']):
            continue
        motion = sample['motion']
        speeds = [motion[key] for key in ('driver_mm_s','left_mm_s','right_mm_s')]
        if not all(type(speed) is int and 0 < speed <= 1500 for speed in speeds) or max(speeds)-min(speeds) > 30:
            continue
        values = {query['key']:{name:field['value'] for name,field in (query['values'] or {}).items()}
                  for query in raw['queries'] if query['key'] in ('pose_after','cutter_position')}
        after, cutter, position = values['pose_after'], values['cutter_position'], sample['position']
        x, y = cutter.get('x'), cutter.get('y')
        accuracy = (position['accuracy_mm'],after.get('accuracyXY'),cutter.get('accuracy'))
        if type(x) is not int or type(y) is not int or not all(type(a) is int and a > 0 for a in accuracy):
            continue
        heading, end_heading = position['heading_deg'], after.get('heading')
        if (heading is None or not number(end_heading,-3600,3600)
            or not number(position['heading_accuracy_deg'],0.1,10)
            or not number(after.get('accuracyHeading'),1,100)
            or abs((end_heading/10-heading+180)%360-180) > 5):
            continue
        span_ms = max(sample['duration_ms'],1000*(timestamp(sample['observed_at'])-timestamp(sample['started_at'])).total_seconds())
        when = timestamp(sample['read_windows']['blade_rpm']['observed_at'])
        yield CutObservation(x,y,sample['blade']['measured_rpm'],max(speeds),span_ms,max(accuracy),int(when.timestamp()*1000))


def cutter_offset(capture):
    values = capture['context'].get('cutter_offset')
    return [values['x'],values['y']] if values else None


def calibrated_squares(point, profile):
    if (point.rpm >= profile['min_rpm'] and point.speed_mm_s <= profile['max_speed_mm_s']
        and point.read_span_ms <= profile['max_read_span_ms']):
        yield from footprint(point.x,point.y,point.radius(profile['width_mm'],profile['margin_mm']))


def save_square(tiles, bounds, column, row, when):
    left,bottom,right,top = bounds
    x,y = (column//CELLS_PER_SIDE)*CELL_MM,(row//CELLS_PER_SIDE)*CELL_MM
    if x+CELL_MM < left or x > right or y+CELL_MM < bottom or y > top:
        return False
    index = (row%CELLS_PER_SIDE)*CELLS_PER_SIDE+column%CELLS_PER_SIDE
    tile = tiles[x,y]
    added = index not in tile
    tile[index] = max(tile.get(index,when),when)
    return added


def tile_rows(tiles):
    return [{'x_mm':x,'y_mm':y,'subcells':sorted(tile.items())} for (x,y),tile in sorted(tiles.items())]


def utc_window(from_day, through_day):
    days = (through_day-from_day).days
    if days < 0:
        raise ValueError('Choose a start date no later than the end date for each window.')
    if days >= 366:
        raise ValueError('Choose no more than 366 days per window.')
    start = (from_day-date(1970,1,1)).days*86_400_000
    return start,start+(days+1)*86_400_000


class CuttingCoverage:
    def __init__(self, store, native):
        self.store = store
        self.native = native

    def profiles(self, mower):
        key = str(serial_number(mower.get('serial_number')))
        row = self.store.detail(mower['id'],CALIBRATION_KIND,key)
        if row and (row.get('model'),row.get('firmware'),row.get('schema_sha256')) == (MODEL,VERSION,SCHEMA_SHA256):
            return row['profiles']
        return []

    def epochs(self, profiles):
        return [(timestamp(profile['effective_at']),profile) for profile in reversed(profiles)]

    def matching_profile(self, epochs, captured_at, offset):
        profile = next((profile for start,profile in epochs if captured_at >= start),None)
        return profile if profile and offset is not None and profile['cutter_offset'] == offset else None

    def calibrate(self, snapshot, site, registration, capture_id, width_mm, margin_mm, expected_revision):
        mower = snapshot['mower']
        serial = serial_number(mower.get('serial_number'))
        profiles = self.profiles(mower)
        if (profiles[-1]['revision'] if profiles else None) != expected_revision:
            raise ValueError('The cutting calibration changed. Refresh before saving.')
        if type(width_mm) is not int or not 100 <= width_mm <= 240 or type(margin_mm) is not int or not 1 <= margin_mm <= 120:
            raise ValueError('Enter a measured cut width of 100–240 mm and a positive additional error bound up to 120 mm.')
        payload = self.native.saved_capture(mower['id'],capture_id)
        if not payload or not capture_matches_mower(payload,serial):
            raise ValueError('Choose a saved native capture for the selected mower and firmware.')
        capture, record = payload['decoded'], payload['record']
        frame = verified_frame(snapshot,site,registration)
        offset = cutter_offset(capture)
        if offset is None or not registered_capture(snapshot,site,registration,frame,capture):
            raise ValueError('The reference capture needs a verified cutter position and EPOS frame.')
        effective = record['captured_at']
        if profiles and timestamp(effective) <= timestamp(profiles[-1]['effective_at']):
            raise ValueError('A replacement calibration needs a newer measured cut.')
        observations = [point for point in cutting_observations(payload)
                        if next(footprint(point.x,point.y,point.radius(width_mm,margin_mm)),None) is not None]
        if len(observations) < 2 or max(math.dist((p.x,p.y),(observations[0].x,observations[0].y)) for p in observations) < SUBCELL_MM:
            raise ValueError('The reference needs distinct mowing observations with enough precision for a footprint.')
        profile = {
            'capture_id':capture_id,'effective_at':effective,'width_mm':width_mm,'margin_mm':margin_mm,'cutter_offset':offset,
            'min_rpm':min(p.rpm for p in observations),'max_speed_mm_s':max(p.speed_mm_s for p in observations),
            'max_read_span_ms':max(p.read_span_ms for p in observations),
        }
        profile['revision'] = fingerprint(profile)
        self.store.save_detail(mower['id'],CALIBRATION_KIND,str(serial),
                               {'model':MODEL,'firmware':VERSION,'schema_sha256':SCHEMA_SHA256,'profiles':[*profiles,profile]})
        return profile

    def view(self, snapshot, site, registration):
        mower = snapshot['mower']
        serial = serial_number(mower.get('serial_number'))
        profiles = self.profiles(mower)
        epochs = self.epochs(profiles)
        frame = verified_frame(snapshot,site,registration)
        candidates, tiles = deque(maxlen=50), defaultdict(dict)
        if frame is not None:
            for payload in self.native.iterate(mower['id']):
                capture, record = payload['decoded'], payload['record']
                if not capture_matches_mower(payload,serial) or not registered_capture(snapshot,site,registration,frame,capture):
                    continue
                offset = cutter_offset(capture)
                if offset is None:
                    continue
                observations = list(cutting_observations(payload))
                if len(observations) >= 2:
                    candidates.append({'id':capture['capture_id'],'observed_at':capture['observed_at'],
                                       'observations':len(observations)})
                captured_at = timestamp(record['captured_at'])
                profile = self.matching_profile(epochs,captured_at,offset)
                if profile is None:
                    continue
                for p in observations:
                    for col,row in calibrated_squares(p,profile):
                        save_square(tiles,site['bounds'],col,row,p.observed_ms)
        return {
            'status':'needs_registration' if frame is None else 'ready' if profiles else 'needs_calibration',
            'registration_read_at':registration['native']['read_at'] if frame else None,
            'mower_id':mower['id'],'map_sha256':site['source_sha256'] if site else None,'cell_size_mm':CELL_MM,
            'subcell_size_mm':SUBCELL_MM,'calibration':profiles[-1] if profiles else None,
            'candidates':list(reversed(candidates)),
            'cells':tile_rows(tiles),
        }

    def compare(self, snapshot, site, registration, earlier, window_a, window_b):
        windows = (window_a,window_b)
        limits = [utc_window(*window) for window in windows]
        mower = snapshot['mower']
        serial = serial_number(mower.get('serial_number'))
        frame = verified_frame(snapshot,site,registration)
        result = {'mower_id':mower['id'],'map_sha256':site['source_sha256'],
                  'earlier_map_sha256':earlier['source_sha256'],
                  'registration_read_at':registration['native']['read_at'] if frame else None}
        if frame is None:
            return {**result,'status':'needs_registration'}
        profiles = self.profiles(mower)
        if not profiles:
            return {**result,'status':'needs_calibration'}
        if earlier.get('mower_id') != mower['id']:
            raise ValueError('Choose a saved map for the selected mower.')

        epochs = self.epochs(profiles)
        archived = earlier['source_sha256'] != site['source_sha256']
        verified_earlier = not archived
        tiles = (defaultdict(dict),defaultdict(dict))
        maps = (earlier,site)
        squares = 0
        for count,payload in enumerate(self.native.iterate(mower['id']),1):
            if count > MAX_COMPARISON_CAPTURES:
                return {**result,'status':'archive_limit'}
            if not capture_matches_mower(payload,serial):
                continue
            capture,record = payload['decoded'],payload['record']
            compatible = registered_capture(snapshot,site,registration,frame,capture)
            if archived and capture['map_sha256'] == earlier['source_sha256'] and capture['frame_matches'] is True:
                if not compatible:
                    return {**result,'status':'unverified_revision'}
                verified_earlier = True
            if not compatible:
                continue
            profile = self.matching_profile(epochs,timestamp(record['captured_at']),cutter_offset(capture))
            if profile is None:
                continue
            for point in cutting_observations(payload):
                active = [index for index,(start,stop) in enumerate(limits) if start<=point.observed_ms<stop]
                if not active:
                    continue
                for col,row in calibrated_squares(point,profile):
                    for index in active:
                        squares += save_square(tiles[index],maps[index]['bounds'],col,row,point.observed_ms)
                        if squares > MAX_COMPARISON_SQUARES:
                            return {**result,'status':'grid_limit'}
        if not verified_earlier:
            return {**result,'status':'unverified_revision'}
        return {**result,'status':'ready','cell_size_mm':CELL_MM,'subcell_size_mm':SUBCELL_MM,
                'calibration_revision':profiles[-1]['revision'],
                'earlier_features':[feature for feature in earlier['features'] if feature['kind'] in ('work_area','stay_out','other_boundary')]
                    if archived else None,
                'windows':{key:{'map_sha256':map_data['source_sha256'],'from_day':window[0].isoformat(),
                                'through_day':window[1].isoformat(),'cells':tile_rows(grid)}
                           for key,map_data,window,grid in zip(('a','b'),maps,windows,tiles,strict=True)}}
