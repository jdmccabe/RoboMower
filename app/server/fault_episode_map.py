"""Map stationary fault positions and recorded travel in the same cells."""
from bisect import bisect_right
from datetime import datetime, timezone
from math import dist

from .activity import INCIDENT_CODES
from .map_locations import LocationError, timestamp
from .onboard_frame import verified_frame
from .satellite_search_map import CELL_MM, MAX_PAIR_SECONDS, TravelCells, saved_position_pairs


EPISODE_LIMIT = 200


def report_span(detail):
    try:
        start = datetime.fromtimestamp(detail['first_report_timestamp']/1000, tz=timezone.utc)
        end = datetime.fromtimestamp(detail['last_report_timestamp']/1000, tz=timezone.utc)
        start = max(start,timestamp(detail['first_observed']))
        end = min(end,timestamp(detail['last_observed']))
    except (LocationError, TypeError, ValueError, OverflowError, OSError):
        return None
    if start < end:
        return start,end


def stationary_cell(before, after, motion):
    if before is None or any(type(motion[key]) is not int or motion[key] != 0
                             for key in ('driver_mm_s','left_mm_s','right_mm_s')):
        return None
    if (not 0 < (after.read_at-before.read_at).total_seconds() <= MAX_PAIR_SECONDS
        or dist(before.point,after.point) > before.accuracy_mm + after.accuracy_mm):
        return None
    cell = after.cell_origin
    return cell if cell is not None and cell == before.cell_origin else None


def fault_episode_map(snapshot, site, registration, activity, native, from_day=None, through_day=None):
    travel = TravelCells(from_day,through_day)
    mid = snapshot['mower']['id']
    frame = verified_frame(snapshot,site,registration)
    saved = activity.fault_episodes(mid,EPISODE_LIMIT+1)
    episodes, anchors = [], []
    for event in saved[:EPISODE_LIMIT]:
        detail = event['data']
        span = report_span(detail)
        if frame and span:
            anchors.append((*span,len(episodes)))
        episodes.append({'id':event['id'],'code':detail['code'],'category':detail['incident_type'],
                         'first_observed':timestamp(detail['first_observed']).astimezone(timezone.utc).isoformat(),
                         'observed_span_seconds':detail['observed_span_seconds'],'beginning':detail['beginning'],
                         'outcome':detail['outcome'],'closure_observed_at':detail['closure_observed_at'],
                         'position':None,'location_status':'no_qualified_cell' if frame else 'needs_registration'})

    if anchors:
        anchors.sort()
        starts = [anchor[0] for anchor in anchors]
        for before,after,motion in saved_position_pairs(snapshot,site,registration,frame,native):
            travel.observe(before,after,motion)
            cell = stationary_cell(before,after,motion)
            if cell is None:
                continue
            index = bisect_right(starts,before.read_at)-1
            if index < 0 or after.checked_at > anchors[index][1]:
                continue
            episode = episodes[anchors[index][2]]
            if episode['location_status']=='conflicting_positions':
                continue
            position = episode['position']
            if position and position['cell_origin']!=list(cell):
                episode.update(position=None,location_status='conflicting_positions')
            elif position is None:
                episode.update(position={'point':list(after.point),'cell_origin':list(cell),
                                         'accuracy_mm':after.accuracy_mm,'read_at':after.read_at.isoformat()},
                               location_status='stationary_during_report_span')

    placed_cells = {tuple(episode['position']['cell_origin']) for episode in episodes if episode['position']}
    return {'mower_id':mid,'map_sha256':site['source_sha256'],'status':'ready' if frame else 'needs_registration',
            'registration_read_at':registration['native']['read_at'] if frame else None,
            'categories':[{'id':key,'label':label} for key,label in INCIDENT_CODES.values()],
            'episodes':episodes,'truncated':len(saved)>EPISODE_LIMIT,'cell_size_mm':CELL_MM,'travel':travel.view(placed_cells)}
