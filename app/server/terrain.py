"""Stationary surveys with checked slope references and a verified EPOS frame."""
from collections import defaultdict, deque
import math
from statistics import median

from .map_locations import VERSION, serial_number, timestamp
from .native_telemetry import SCHEMA_SHA256, capture_matches_mower, frame_matches, number
from .onboard_frame import verified_frame
from .validation import fingerprint


CELL_MM = 1000
CALIBRATION_KIND = 'terrain-calibration'
MODEL = 'stationary-tilt-v1'
DIRECTION_MIN_SLOPE_DEG = 3
DIRECTION_HEADING_LIMIT_DEG = 5
DIRECTION_REFERENCE_TOLERANCE_DEG = 10
DIRECTION_CELL_SPREAD_DEG = 15
REPEAT_HEADING_GAP_DEG = 60


def stationary_tilt(capture):
    samples = capture['samples']
    if len(samples) < 3:
        return None
    rolls, pitches, counters = [], [], set()
    for sample in samples:
        sensor, motion = sample['orientation'], sample['motion']
        speeds = (motion['driver_mm_s'], motion['right_mm_s'], motion['left_mm_s'], sample['blade']['measured_rpm'])
        rotations = (motion['right_rotation_raw'], motion['left_rotation_raw'])
        roll, pitch = sensor['roll_deg'], sensor['pitch_deg']
        if (sample['state']['state'] != 2 or sensor['sensor_ok'] is not True or sensor['imu_ready'] is not True
            or any(type(speed) is not int or speed != 0 for speed in speeds)
            or any(type(count) is not int for count in rotations)
            or not number(roll, -45, 45) or not number(pitch, -45, 45)):
            return None
        counters.add(rotations)
        rolls.append(roll)
        pitches.append(pitch)
    if len(counters) != 1 or max(rolls)-min(rolls) > 1 or max(pitches)-min(pitches) > 1:
        return None
    return median(rolls), median(pitches)


def reported_slope(capture):
    """Display the mower's slope getter as an estimate, without inventing a zero/scale."""
    slopes=[]
    for sample in capture['samples']:
        sensor=sample['orientation']
        value=sensor.get('slope_deg')
        if (sample['state']['state'] not in (2,5,6) or sensor['sensor_ok'] is not True
            or sensor['imu_ready'] is not True or not number(value,-45,45)):
            return None
        slopes.append(abs(value))
    return median(slopes) if slopes and max(slopes)-min(slopes)<=1 else None


def grade(tilt, zero):
    return tuple(math.tan(math.radians(value-offset)) for value, offset in zip(tilt, zero))


def angle_from_grade(value):
    return math.degrees(math.atan(value))


def angle_delta(angle, reference):
    return (angle-reference+180)%360-180


def relative_angles(angles):
    return [angle_delta(angle,angles[0]) for angle in angles]


def heading_for(capture):
    positions = [sample['position'] for sample in capture['samples']]
    headings = [position['heading_deg'] for position in positions]
    if not all(number(heading, -360, 360) and number(position['heading_accuracy_deg'], 0.1, 10)
               for heading, position in zip(headings, positions)):
        return None
    if max(map(abs,relative_angles(headings))) <= 10:
        return headings[0]
    return None


def end_pose(raw):
    return next(row['values'] for row in raw['queries'] if row['key']=='pose_after') or {}


def direction_heading(payload):
    headings = []
    for sample, raw in zip(payload['decoded']['samples'],payload['record']['samples'],strict=True):
        quality,position = sample['quality'],sample['position']
        if not (quality['position_available'] and quality['within_pairing_window']):
            return None
        after = end_pose(raw)
        end = (after.get('heading') or {}).get('value')
        end_accuracy = (after.get('accuracyHeading') or {}).get('value')
        if (not number(position['heading_deg'],-360,360)
            or not number(position['heading_accuracy_deg'],0.1,DIRECTION_HEADING_LIMIT_DEG)
            or not number(end,-3600,3600) or not number(end_accuracy,1,10*DIRECTION_HEADING_LIMIT_DEG)):
            return None
        headings.extend((position['heading_deg'],end/10))
    turns = relative_angles(headings)
    if turns and max(turns)-min(turns) <= DIRECTION_HEADING_LIMIT_DEG:
        return (headings[0]+median(turns))%360
    return None


def fit_direction(frame, bearing, references, incline_grades):
    if not number(bearing,0,360) or bearing==360:
        raise ValueError('Enter a downhill bearing from 0° up to 360° clockwise from north.')
    headings = [direction_heading(reference) for reference in references]
    if None in headings:
        raise ValueError('Both incline captures need reliable headings before and after the tilt readings.')
    tilts = [math.degrees(math.atan2(*components)) for components in incline_grades]
    heading_turn = angle_delta(headings[1],headings[0])
    tilt_turn = angle_delta(tilts[1],tilts[0])
    # From facing downhill to downhill on the right, world heading turns left
    # by 90 degrees and the slope moves right by 90 degrees in the mower frame.
    heading_sign = 1 if heading_turn<0 else -1
    tilt_sign = 1 if tilt_turn>0 else -1
    heading_turn *= heading_sign
    tilt_turn *= tilt_sign
    error = max(abs(heading_turn+90),abs(tilt_turn-90),abs(heading_turn+tilt_turn))
    if error>DIRECTION_REFERENCE_TOLERANCE_DEG:
        raise ValueError('The incline captures do not agree with a quarter-turn from facing downhill to downhill on the right.')
    return {'frame_id':frame.hex(),'reference_bearing_deg':bearing,'heading_sign':heading_sign,
            'heading_reference_deg':headings[0],'tilt_sign':tilt_sign,'tilt_reference_deg':tilts[0],
            'check_error_deg':round(error,1)}


def native_reference_bearing(references):
    """Require observed cutter geometry to prove native heading's ENU sign."""
    for reference in references:
        offset=reference['decoded']['context'].get('cutter_offset') or {}
        x,y=offset.get('x'),offset.get('y')
        if not number(x,50,500) or not number(y,-10,10):
            raise ValueError('Native heading reference needs a checked forward cutter offset.')
        if direction_heading(reference) is None:
            raise ValueError('Native heading reference needs reliable paired headings.')
        for sample in reference['decoded']['samples']:
            p=sample['position'];h=math.radians(p['heading_deg'])
            actual=[p.get('cutter_x_mm'),p.get('cutter_y_mm')]
            expected=[p['x_mm']+x*math.cos(h)-y*math.sin(h),p['y_mm']+x*math.sin(h)+y*math.cos(h)]
            if any(not number(a,-10000000,10000000) or abs(a-b)>3 for a,b in zip(actual,expected)):
                raise ValueError('Observed cutter positions do not establish the native heading convention.')
    return (90-direction_heading(references[0]))%360


def direction_for_frame(calibration, frame):
    direction = (calibration or {}).get('direction')
    return direction if frame is not None and direction and direction['frame_id']==frame.hex() else None


def mapped_heading(heading, direction):
    turn = direction['heading_sign']*angle_delta(heading,direction['heading_reference_deg'])
    return (direction['reference_bearing_deg']+turn)%360


def downhill_bearing(heading, components, direction):
    relative = direction['tilt_sign']*angle_delta(math.degrees(math.atan2(*components)),direction['tilt_reference_deg'])
    return (mapped_heading(heading,direction)+relative)%360


def repeat_downhill(observations):
    if len(observations)<2:
        return None
    headings,bearings = zip(*observations)
    turns = relative_angles(headings)
    offsets = relative_angles(bearings)
    spread = max(offsets)-min(offsets)
    if max(turns)-min(turns)<REPEAT_HEADING_GAP_DEG or spread>DIRECTION_CELL_SPREAD_DEG:
        return None
    return {'bearing_deg':round((bearings[0]+median(offsets))%360,1)%360,
            'observations':len(bearings),'spread_deg':round(spread,1)}


def tile_for(capture, record, bounds):
    tile = None
    for sample, raw in zip(capture['samples'], record['samples'], strict=True):
        if not (sample['quality']['position_available'] and sample['quality']['within_pairing_window']):
            return None
        position = sample['position']
        # Stored raw captures retain the second accuracy even on older app versions.
        end_accuracy = (end_pose(raw).get('accuracyXY') or {}).get('value')
        for x, y, accuracy in (
            (position['x_mm'], position['y_mm'], position['accuracy_mm']),
            (position['end_x_mm'], position['end_y_mm'], end_accuracy),
        ):
            if type(x) is not int or type(y) is not int or type(accuracy) is not int or not 0 < accuracy <= 250:
                return None
            if not (bounds[0] <= x-accuracy and x+accuracy <= bounds[2]
                    and bounds[1] <= y-accuracy and y+accuracy <= bounds[3]):
                return None
            low = ((x-accuracy)//CELL_MM, (y-accuracy)//CELL_MM)
            high = ((x+accuracy)//CELL_MM, (y+accuracy)//CELL_MM)
            if low != high or (tile is not None and low != tile):
                return None
            tile = low
    return tile


class TerrainSurvey:
    def __init__(self, store, native):
        self.store = store
        self.native = native

    def calibration(self, mower):
        key = str(serial_number(mower.get('serial_number')))
        row = self.store.detail(mower['id'], CALIBRATION_KIND, key)
        if row and (row.get('model'), row.get('firmware'), row.get('schema_sha256')) == (MODEL, VERSION, SCHEMA_SHA256):
            return row
        return None

    def calibrate(self, snapshot, capture_ids, reference_deg, expected_revision, downhill_bearing_deg=None, native_heading_reference=False, *,
                  site=None, registration=None):
        mower = snapshot['mower']
        serial = serial_number(mower.get('serial_number'))
        if serial is None or len(capture_ids) != 3 or len(set(capture_ids)) != 3 or not number(reference_deg, 3, 25):
            raise ValueError('Choose three different captures and a measured incline between 3° and 25°.')
        previous = self.calibration(mower)
        if (previous or {}).get('revision') != expected_revision:
            raise ValueError('The terrain calibration changed. Refresh before saving.')
        references, tilts = [], []
        for capture_id in capture_ids:
            payload = self.native.saved_capture(mower['id'], capture_id)
            if not payload or not capture_matches_mower(payload, serial):
                raise ValueError('Each reference must be a saved capture for this mower and firmware.')
            capture = payload['decoded']
            tilt = stationary_tilt(capture)
            if tilt is None:
                raise ValueError('Each reference needs three stable stopped samples with zero wheel and blade speed.')
            references.append(payload)
            tilts.append(tilt)
        zero, incline, check = tilts
        if max(map(abs,zero)) > 8:
            raise ValueError('The level reference reports too much tilt. Check the surface and capture again.')
        a, b = grade(incline,zero), grade(check,zero)
        length, check_length = math.hypot(*a), math.hypot(*b)
        if not length or not check_length or sum(x*y for x,y in zip(a,b)) > 0.5*length*check_length:
            raise ValueError('The incline captures need different chassis headings on the same surface.')
        scale = math.tan(math.radians(reference_deg))/length
        error = abs(angle_from_grade(scale*check_length)-reference_deg)
        if not 0.75 <= scale <= 1.25 or error > 1.5:
            raise ValueError('The measured incline and the tilt readings disagree. Check the reference captures.')
        calibration = {
            'model':MODEL,'firmware':VERSION,'schema_sha256':SCHEMA_SHA256,
            'capture_ids':capture_ids,'reference_deg':reference_deg,'zero_deg':list(zero),'scale':scale,
            'check_error_deg':round(error,3),
            'reference_through':max((reference['decoded']['observed_at'] for reference in references),key=timestamp),
        }
        if native_heading_reference:
            if downhill_bearing_deg is not None:raise ValueError('Choose native heading or a measured bearing, not both.')
            downhill_bearing_deg=native_reference_bearing(references[1:])
        if downhill_bearing_deg is not None:
            frame = verified_frame(snapshot,site,registration)
            incline_references = references[1:]
            if frame is None or not all(frame_matches(snapshot,site,registration,reference['decoded']['context'])
                                        for reference in incline_references):
                raise ValueError('Both incline captures must match the current registered EPOS frame.')
            calibration['direction'] = fit_direction(frame,downhill_bearing_deg,incline_references,(a,b))
            calibration['direction']['source']='native_heading_and_owner_placement' if native_heading_reference else 'owner_bearing'
            if native_heading_reference and calibration['direction']['heading_sign']!=-1:
                raise ValueError('The quarter-turn contradicts the observed native heading convention.')
        calibration['revision'] = fingerprint(calibration)
        self.store.save_detail(mower['id'], CALIBRATION_KIND, str(serial), calibration)
        return calibration

    def view(self, snapshot, site, registration):
        mower = snapshot['mower']
        serial = serial_number(mower.get('serial_number'))
        calibration = self.calibration(mower)
        frame = verified_frame(snapshot,site,registration)
        direction = direction_for_frame(calibration,frame)
        reference_through = timestamp(calibration['reference_through']) if calibration else None
        candidates, tiles = deque(maxlen=50), defaultdict(list)
        capture_count=0
        bearings = defaultdict(list)
        for payload in self.native.iterate(mower['id']):
            if not capture_matches_mower(payload,serial):
                continue
            capture = payload['decoded']
            capture_count+=1
            tilt = stationary_tilt(capture)
            if tilt is not None:
                candidates.append({'id':capture['capture_id'],'observed_at':capture['observed_at'],
                                   'roll_deg':tilt[0],'pitch_deg':tilt[1]})
            if frame is None or not frame_matches(snapshot,site,registration,capture['context']):
                continue
            if calibration:
                if tilt is None or timestamp(capture['observed_at']) <= reference_through:
                    continue
                components = grade(tilt,calibration['zero_deg'])
                slope = angle_from_grade(calibration['scale']*math.hypot(*components))
            else:
                slope = reported_slope(capture)
                if slope is None:
                    continue
            tile = tile_for(capture,payload['record'],site['bounds'])
            if tile is None:
                continue
            if not calibration or slope <= calibration['reference_deg'] + 1.5:
                tiles[tile].append((slope,heading_for(capture)))
                if direction and DIRECTION_MIN_SLOPE_DEG<=slope<=calibration['reference_deg']:
                    heading = direction_heading(payload)
                    if heading is not None:
                        bearings[tile].append((heading,downhill_bearing(heading,components,direction)))

        cells = []
        for (x,y), observations in sorted(tiles.items()):
            slopes, headings = zip(*observations)
            known = [heading for heading in headings if heading is not None]
            turns = relative_angles(known)
            spread = max(slopes)-min(slopes)
            if spread > 2:
                quality = 'conflicting'
            elif turns and max(turns)-min(turns) >= REPEAT_HEADING_GAP_DEG:
                quality = 'cross_heading'
            else:
                quality = 'repeated' if len(slopes)>1 else 'single'
            slope = median(slopes)
            cell = {'x_mm':x*CELL_MM,'y_mm':y*CELL_MM,'slope_deg':None if quality=='conflicting' else round(slope,1),
                    'observations':len(slopes),'spread_deg':round(spread,1),'quality':quality}
            if direction:
                cell['downhill'] = repeat_downhill(bearings[(x,y)]) if quality!='conflicting' and slope>=DIRECTION_MIN_SLOPE_DEG else None
            cells.append(cell)
        return {
            'status':'ready' if frame else 'needs_registration',
            'measurement_source':'reference_calibrated' if calibration else 'mower_reported',
            'capture_count':capture_count,
            'mower_id':mower['id'],'map_sha256':site['source_sha256'] if site else None,'cell_size_mm':CELL_MM,
            'calibration':calibration,'direction_ready':direction is not None,'candidates':list(reversed(candidates)),'cells':cells,
            'registration_read_at':registration['native']['read_at'] if frame else None,
        }
