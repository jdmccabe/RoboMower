"""Associate a saved search episode with a recent, independently recorded prior position."""
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import math

from .activity import GAP_SECONDS, SEARCH_SECONDS
from .map_locations import LocationError, serial_number, timestamp
from .native_telemetry import capture_matches_mower, registered_capture
from .onboard_frame import verified_frame


CELL_MM = 2000
MAX_ACCURACY_MM = 500
MAX_READ_AGE_SECONDS = 30
EPISODE_LIMIT = 200
MAX_TRAVEL_CELLS = 10_000
MAX_PAIR_SECONDS = 2
MAX_SPEED_MM_S = 1500


@dataclass(frozen=True)
class PositionReading:
    point: tuple[int, int]
    accuracy_mm: int
    read_at: datetime
    checked_at: datetime
    source: str

    @property
    def cell_origin(self):
        x,y = self.point
        accuracy = self.accuracy_mm
        low = ((x-accuracy)//CELL_MM, (y-accuracy)//CELL_MM)
        high = ((x+accuracy)//CELL_MM, (y+accuracy)//CELL_MM)
        return (low[0]*CELL_MM,low[1]*CELL_MM) if low==high else None

    def reference(self, report_at, travel_supported):
        cell = self.cell_origin
        return {'point':list(self.point), 'accuracy_mm':self.accuracy_mm, 'read_at':self.read_at.isoformat(),
                'age_seconds':(report_at-self.read_at).total_seconds(), 'source':self.source,
                'cell_origin':list(cell) if cell is not None else None, 'travel_supported':travel_supported}


def position_reading(point, accuracy, read_at, checked_at, source, bounds):
    if (not isinstance(point,(list,tuple)) or len(point)!=2 or any(type(axis) is not int for axis in point)
        or type(accuracy) is not int or not 0<accuracy<=MAX_ACCURACY_MM):
        return None
    x,y = point
    if not (bounds[0]<=x-accuracy<=x+accuracy<=bounds[2] and bounds[1]<=y-accuracy<=y+accuracy<=bounds[3]):
        return None
    try:
        read = timestamp(read_at)
        checked = timestamp(checked_at)
    except LocationError:
        return None
    if read<=checked:
        return PositionReading((x,y),accuracy,read,checked,source)


def nearby_position(registration, bounds):
    latest = registration['native']
    if latest['ready'] is True and latest['reliable'] is True:
        return position_reading(latest['position'],latest['accuracy_mm'],latest['position_read_at'],
                                latest['read_at'],'nearby_position',bounds)


def saved_position_pairs(snapshot, site, registration, frame, native):
    bounds = site['bounds']
    mower = snapshot['mower']
    serial = serial_number(mower.get('serial_number'))
    for payload in native.iterate(mower['id']):
        decoded = payload['decoded']
        if not capture_matches_mower(payload,serial) or not registered_capture(snapshot,site,registration,frame,decoded):
            continue
        for sample,raw in zip(decoded['samples'],payload['record']['samples'],strict=True):
            quality = sample['quality']
            if not (quality['position_available'] and quality['within_pairing_window']):
                continue
            after = next(row for row in raw['queries'] if row['key']=='pose_after')
            accuracy_after = ((after.get('values') or {}).get('accuracyXY') or {}).get('value')
            if type(accuracy_after) is not int or accuracy_after<=0:
                continue
            pos = sample['position']
            after_reading = position_reading((pos['end_x_mm'],pos['end_y_mm']),max(pos['accuracy_mm'],accuracy_after),
                                             sample['read_windows']['pose_after']['observed_at'],sample['observed_at'],
                                             'native_capture',bounds)
            if after_reading:
                before_reading = position_reading((pos['x_mm'],pos['y_mm']),pos['accuracy_mm'],
                                                  sample['read_windows']['pose_before']['observed_at'],sample['observed_at'],
                                                  'native_capture',bounds)
                yield before_reading,after_reading,sample['motion']


def edge_clearance(reading, cell):
    x,y = reading.point
    left,top = cell
    return min(x-left,left+CELL_MM-x,y-top,top+CELL_MM-y)-reading.accuracy_mm


def paired_travel(before, after, motion):
    if before is None:
        return ()
    first,last = before.cell_origin,after.cell_origin
    if first is None or last is None:
        return ()
    span = (after.read_at-before.read_at).total_seconds()
    speeds = [motion[key] for key in ('driver_mm_s','left_mm_s','right_mm_s')]
    if (not 0<span<=MAX_PAIR_SECONDS or not all(type(speed) is int and abs(speed)<=MAX_SPEED_MM_S for speed in speeds)
        or not speeds[0] or not any(speeds[1:])):
        return ()
    displacement = math.dist(before.point,after.point)-before.accuracy_mm-after.accuracy_mm
    if not 1<=displacement<=MAX_SPEED_MM_S*span:
        return ()
    leaving,arriving = edge_clearance(before,first),edge_clearance(after,last)
    if first==last:
        # A path staying in the cell covers the displacement. A detour pays both edge clearances.
        distance = min(int(displacement),leaving+arriving)
        return ((first,distance,0),) if distance>0 else ()
    # Count only portions in the known endpoints' cells. The intervening route is unknown.
    return tuple((cell,distance,entries) for cell,distance,entries in ((first,leaving,0),(last,arriving,1)) if distance>0)


class TravelCells:
    def __init__(self, from_day, through_day):
        if from_day is not None and through_day is not None and from_day>through_day:
            raise ValueError('Choose a start date no later than the end date.')
        self.from_day = from_day
        self.through_day = through_day
        self.cells = {}
        self.last_end = None
        self.limit_reached = False

    def observe(self, before, after, motion):
        parts = paired_travel(before,after,motion)
        if not parts or self.last_end is not None and before.read_at<self.last_end:
            return None
        day = after.read_at.astimezone(timezone.utc).date()
        if before.read_at.astimezone(timezone.utc).date()!=day:
            return None
        self.last_end = after.read_at
        if ((self.from_day is None or day>=self.from_day) and (self.through_day is None or day<=self.through_day)
            and not self.limit_reached):
            for origin,distance,entries in parts:
                cell = self.cells.setdefault(origin,{'origin':list(origin),'distance_mm':0,'pair_count':0,'entry_count':0})
                cell['distance_mm'] += distance
                cell['pair_count'] += 1
                cell['entry_count'] += entries
            if len(self.cells)>MAX_TRAVEL_CELLS:
                self.cells.clear()
                self.limit_reached = True
        if any(cell==after.cell_origin for cell,_,_ in parts):
            return day.isoformat()

    def view(self, origins=None):
        return {'from_day':self.from_day.isoformat() if self.from_day else None,
                'through_day':self.through_day.isoformat() if self.through_day else None,
                'cells':[cell for origin,cell in sorted(self.cells.items()) if origins is None or origin in origins],
                'limit_reached':self.limit_reached}


def report_reference(detail, first_observed, duration):
    first,last = detail.get('first_report_timestamp'),detail.get('last_report_timestamp')
    if (first_observed is None or duration is None or type(first) is not int or type(last) is not int
        or not 0<first<last):
        return None
    try:
        if (last-first)/1000!=duration:
            return None
        reported = datetime.fromtimestamp(first/1000,tz=timezone.utc)
    except (OSError, OverflowError, ValueError):
        return None
    if 0<=(first_observed-reported).total_seconds()<=GAP_SECONDS:
        return reported


def satellite_search_map(snapshot, site, registration, activity, native, from_day=None, through_day=None):
    mid = snapshot['mower']['id']
    frame = verified_frame(snapshot,site,registration)
    travel = TravelCells(from_day,through_day)
    events = activity.satellite_searches(mid,EPISODE_LIMIT+1)
    episodes, anchors = [], []
    for event in events[:EPISODE_LIMIT]:
        detail = event['data']
        duration = detail.get('duration_seconds')
        if not (type(duration) in (int,float) and SEARCH_SECONDS<duration<math.inf):
            duration = None
        try:
            first_observed = timestamp(detail.get('first_observed'))
        except LocationError:
            first_observed = None
        reported = report_reference(detail,first_observed,duration)
        if frame and reported:
            anchors.append((reported,len(episodes)))
        episodes.append({'id':event['id'], 'first_observed':(first_observed or timestamp(event['observed_at'])).astimezone(timezone.utc).isoformat(),
                         'duration_seconds':duration, 'outcome':detail.get('outcome'), 'prior_position':None,
                         'location_status':'needs_registration' if not frame else 'no_recent_position' if reported else 'unmatched_report_time'})

    if frame:
        anchors.sort()
        times = [when for when,_ in anchors]
        matches = {}

        def match_reading(reading, travel_day):
            begin = bisect_left(times,reading.checked_at)
            end = bisect_right(times,reading.read_at+timedelta(seconds=MAX_READ_AGE_SECONDS))
            for when,index in anchors[begin:end]:
                previous = matches.get(index)
                if previous is None or reading.read_at>previous[0]:
                    matches[index] = (reading.read_at,reading,when,travel_day)
                elif reading.read_at==previous[0] and previous[1] is not None:
                    if reading.point!=previous[1].point:
                        matches[index] = (reading.read_at,None,when,None)
                    elif reading.accuracy_mm>previous[1].accuracy_mm:
                        matches[index] = (reading.read_at,reading,when,travel_day)

        latest = nearby_position(registration,site['bounds'])
        if latest:
            match_reading(latest,None)
        for before,after,motion in saved_position_pairs(snapshot,site,registration,frame,native):
            match_reading(after,travel.observe(before,after,motion))
        for index,(_,reading,when,travel_day) in matches.items():
            if reading:
                episode = episodes[index]
                supported = travel_day==episode['first_observed'][:10]
                episode.update(prior_position=reading.reference(when,supported),location_status='prior_position')
            else:
                episodes[index]['location_status'] = 'conflicting_positions'

    return {'mower_id':mid, 'map_sha256':site['source_sha256'], 'status':'ready' if frame else 'needs_registration',
            'episodes':episodes, 'truncated':len(events)>EPISODE_LIMIT, 'cell_size_mm':CELL_MM,
            'max_accuracy_mm':MAX_ACCURACY_MM, 'max_read_age_seconds':MAX_READ_AGE_SECONDS,
            'registration_read_at':registration['native']['read_at'] if frame else None, 'travel':travel.view()}
