"""Prepare independent saved Bluetooth pose brackets for PC motion replay."""
from .map_locations import serial_number, timestamp
from .native_telemetry import capture_matches_mower, number, registered_capture
from .onboard_frame import verified_frame
from .satellite_search_map import position_reading
from .terrain import DIRECTION_HEADING_LIMIT_DEG, direction_for_frame, mapped_heading


MAX_RECENT_CAPTURES = 50
MAX_WINDOWS = 50
MAX_BRACKET_MS = 500
MAX_SPEED_MM_S = 1500
MAX_SPEED_READ_SPAN_MS = 100
MAX_CLOCK_DISAGREEMENT_MS = 20
SPEED_KEYS = ('driver_speed','wheel_left_speed','wheel_right_speed')


def replay_pose(row, checked_at, bounds, direction):
    values = {name:field['value'] for name,field in (row['values'] or {}).items()}
    heading,heading_accuracy = values.get('heading'),values.get('accuracyHeading')
    if not number(heading,-3600,3600) or not number(heading_accuracy,1,10*DIRECTION_HEADING_LIMIT_DEG):
        return None
    reading = position_reading((values.get('x'),values.get('y')),values.get('accuracyXY'),
                               row['observed_at'],checked_at,'native_capture',bounds)
    if reading is None:
        return None
    return {'point':list(reading.point),'headingDeg':mapped_heading(heading/10,direction),
            'positionErrorMm':reading.accuracy_mm,'headingErrorDeg':heading_accuracy/10+direction['check_error_deg']}


def replay_window(sample, raw, bounds, direction, reference_through):
    quality = sample['quality']
    if not (quality['position_available'] and quality['within_pairing_window']):
        return None
    rows = {row['key']:row for row in raw['queries']}
    before,after = rows['pose_before'],rows['pose_after']
    start = timestamp(before['observed_at'])
    end = timestamp(after['observed_at'])
    span_ms = (end-start).total_seconds()*1000
    if start<=reference_through or not 1<=span_ms<=MAX_BRACKET_MS:
        return None
    checked = sample['observed_at']
    wall_ms = (timestamp(checked)-timestamp(sample['started_at'])).total_seconds()*1000
    if abs(wall_ms-sample['duration_ms'])>MAX_CLOCK_DISAGREEMENT_MS:
        return None
    speed_start = min(timestamp(rows[key]['started_at']) for key in SPEED_KEYS)
    speed_end = max(timestamp(rows[key]['observed_at']) for key in SPEED_KEYS)
    speed_span_ms = (speed_end-speed_start).total_seconds()*1000
    if not start<=speed_start<speed_end<=end or speed_span_ms>MAX_SPEED_READ_SPAN_MS:
        return None
    motion = sample['motion']
    driver,left,right = (motion[key] for key in ('driver_mm_s','left_mm_s','right_mm_s'))
    if any(type(speed) is not int or abs(speed)>MAX_SPEED_MM_S for speed in (driver,left,right)) or not (left or right):
        return None
    anchor = replay_pose(before,checked,bounds,direction)
    fix = replay_pose(after,checked,bounds,direction)
    if anchor is None or fix is None:
        return None
    return {'id':sample['id'],'sample_index':raw['index'],'started_at':start.isoformat(),
            'speed_read_span_ms':round(speed_span_ms,3),'anchor':anchor,
            'step':{'endMs':round(span_ms),'driverMmS':driver,'leftMmS':left,'rightMmS':right,
                    'fix':{**fix,'reliable':True,'sameFrame':True}}}


def saved_replay_windows(snapshot, site, registration, calibration, native):
    mower = snapshot['mower']
    frame = verified_frame(snapshot,site,registration)
    direction = direction_for_frame(calibration,frame)
    windows = []
    view = {'mower_id':mower['id'],'map_sha256':site['source_sha256'],
            'registration_read_at':registration['native']['read_at'] if frame is not None else None,
            'calibration_revision':(calibration or {}).get('revision'),
            'status':'needs_registration' if frame is None else 'needs_heading_calibration' if direction is None else 'ready',
            'windows':windows}
    if direction is None:
        return view
    reference_through = timestamp(calibration['reference_through'])
    serial = serial_number(mower.get('serial_number'))
    for payload in native.recent(mower['id'],MAX_RECENT_CAPTURES):
        capture = payload['decoded']
        if not capture_matches_mower(payload,serial) or not registered_capture(snapshot,site,registration,frame,capture):
            continue
        for sample,raw in zip(reversed(capture['samples']),reversed(payload['record']['samples']),strict=True):
            window = replay_window(sample,raw,site['bounds'],direction,reference_through)
            if window is not None:
                windows.append(window)
            if len(windows)>=MAX_WINDOWS:
                return view
    return view
