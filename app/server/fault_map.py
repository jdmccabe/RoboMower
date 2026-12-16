"""Reported-fault GPS locations, not inferred impacts or measured outage durations."""
from .map_locations import VERSION,LocationError,geo_to_local,serial_number

CATEGORIES=[{'id':'trapped','label':'Trapped reports','codes':[9]},
            {'id':'collision','label':'Chassis collision reports','codes':[148]},
            {'id':'position','label':'Position-fix reports (duration unknown)','codes':[93,111]},
            {'id':'dock','label':'Stuck in charging station reports','codes':[16]},
            {'id':'lift','label':'Lift reports','codes':[14,15]}]


def fault_map(snapshot,site,registered,archive):
    mid=snapshot['mower']['id'];native=(registered or {}).get('native') or {};serial=serial_number(snapshot['mower'].get('serial_number'))
    valid=bool(site and registered and archive.get('mower_id')==mid and registered.get('mower_id')==mid
        and registered.get('serial_number')==serial and native.get('serial_number')==serial and native.get('version')==VERSION
        and registered.get('map_sha256')==site.get('source_sha256') and (registered.get('calibration') or {}).get('geographic_verified') is True and native.get('origin'))
    classification={code:c['id'] for c in CATEGORIES for code in c['codes']};counts={c['id']:0 for c in CATEGORIES};reports=[];unclassified=0;unlocated=0;off_map=0
    source_matches=archive.get('source')=='cloud' and archive.get('mower_id')==mid
    for message in archive.get('entries',[]) if source_matches else []:
        category=classification.get(message['code'])
        if not category:unclassified+=1;continue
        counts[category]+=1;point=None
        location='conflicting_reports' if message.get('location_ambiguous') else 'reported_gps' if message.get('latitude') is not None and message.get('longitude') is not None else 'not_reported'
        if location in ('not_reported','conflicting_reports'):unlocated+=1
        elif not valid:location='unregistered'
        else:
            try:point=list(geo_to_local(native['origin'],{'latitude':message['latitude'],'longitude':message['longitude']}))
            except LocationError:location='not_reported';unlocated+=1
        outside=bool(point and not (site['bounds'][0]<=point[0]<=site['bounds'][2] and site['bounds'][1]<=point[1]<=site['bounds'][3]))
        off_map+=int(outside)
        reports.append({'id':message['id'],'code':message['code'],'category':category,'time':message['time'],'severity':message['severity'],
                        'point':point,'location':location,'off_map':outside,'duration_seconds':None})
    return {'status':'ready' if valid else 'needs_registration','mower_id':mid,'map_sha256':site.get('source_sha256') if site else None,
            'registration_read_at':native.get('read_at') if valid else None,
            'categories':CATEGORIES,'counts':counts,'reports':reports,'unclassified_reports':unclassified,'unlocated_reports':unlocated,
            'off_map_reports':off_map,'archived_messages':archive.get('total',0) if source_matches else 0,'truncated':archive.get('truncated',False) if source_matches else False,'cell_size_mm':5000,
            'clock':'mower_local_without_timezone','time_unit':'raw_seconds_or_milliseconds','position_accuracy':'not_supplied',
            'note':'Counts are unique code-and-mower-clock reports. GPS is reported without fix time/accuracy. No physical-event rate, radar avoidance or outage duration is inferred.'}
