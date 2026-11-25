"""Bounded chart projections of saved measurements with separate source clocks."""
from heapq import nlargest
from hashlib import sha256
import json
import re
import sqlite3
from statistics import median

from .activity import GAP_SECONDS, stamp
from .collector_history import saved_logs
from .map_locations import LocationError, VERSION, decode_capture, epos_observation, quality_enum_names, schema, serial_number
from .native_telemetry import capture_matches_mower, number
from .onboard_protocol import ProtocolError, parse_record


GAP_MS = GAP_SECONDS * 1000
CAPTURE_LIMIT = 30
COLLECTOR_LIMIT = 512
ONBOARD_BOOT_LIMIT = 30
ONBOARD_RECORD_LIMIT = 512
EPOS_CAPTURE_LIMIT = 100
EPOS_SCAN_LIMIT = 256
EPOS_CAPTURE_NAME = re.compile(r'locations-[0-9]{8}T[0-9]{12}Z\.json')
NEARBY = (
    ('roll','Roll','°','orientation','roll_deg','orientation'),
    ('pitch','Pitch','°','orientation','pitch_deg','orientation'),
    ('yaw','Yaw','°','orientation','yaw_deg','orientation'),
    ('slope','Reported slope','°','orientation','slope_deg','slope'),
    ('blade_rpm','Blade speed','rpm','blade','measured_rpm','blade_rpm'),
    ('left_wheel','Left wheel speed','mm/s','motion','left_mm_s','wheel_left_speed'),
    ('right_wheel','Right wheel speed','mm/s','motion','right_mm_s','wheel_right_speed'),
    ('drive_speed','Drive speed','mm/s','motion','driver_mm_s','driver_speed'),
    ('position_accuracy','Reported position accuracy','mm','position','accuracy_mm','pose_before'),
)
COLLECTOR = (('roll','Roll','roll_deg'),('pitch','Pitch','pitch_deg'),('slope','Reported slope','slope_deg'))
ONBOARD = (
    ('roll','Roll','°','roll_tenths',10),('pitch','Pitch','°','pitch_tenths',10),
    ('slope','Reported slope','°','slope_tenths',10),
    ('left_wheel','Left wheel speed','mm/s','wheel_left_mm_s',1),
    ('right_wheel','Right wheel speed','mm/s','wheel_right_mm_s',1),
)
EPOS = (
    ('gps_satellites','GPS satellites used','satellites','Gnss.GetNumSatUsed','numSatUsed'),
    ('rtk_satellites','RTK satellites used','satellites','GnssRtk.GetNumSatUsed','numSatUsed'),
    ('gps_fix','GPS fix','state','Gnss.GetGpsFix','gpsFix'),
    ('rtk_solution','RTK solution','state','GnssRtk.GetRtkSolution','solution'),
    ('gps_accuracy','GPS horizontal accuracy estimate','mm','Gnss.GetPvtData','horizontal'),
    ('local_accuracy','Local position accuracy estimate','mm','LocalPosition.GetCoordinate2D','accuracy'),
    ('reference_signal','Reference station signal','%','ReferenceStation.GetSignalQuality','signalQuality'),
    ('reference_available','Reference station availability','state','ReferenceStation.GetAvailable','available'),
    ('reference_channel','Reference correction channel','state','ReferenceStation.GetCorrectionDataChannel','channel'),
    ('cloud_signal','Cloud correction signal','%','EposService.GetSignalQuality','signalQuality'),
    ('cloud_enabled','Cloud corrections enabled','state','EposService.GetEnabled','enabled'),
    ('cloud_connection','Cloud correction connection','state','EposService.GetConnectionStatus','connectionStatus'),
    ('cloud_state','Cloud correction request state','state','EposService.GetState','state'),
    ('cloud_service_status','Cloud correction service status','state','EposService.GetServiceStatus','status'),
)


def milliseconds(value):
    try:
        return int(stamp(value).timestamp() * 1000)
    except (ValueError, OverflowError, OSError):
        return None


def point(x, value, boundary, detail, limited=False, **clocks):
    return {'x':x, 'value':value, 'break_before':boundary,
            'quality':'missing' if value is None else 'limited' if limited else 'recorded',
            'detail':detail, **clocks}


def series(key, label, unit, points):
    return {'key':key, 'label':label, 'unit':unit, 'points':points}


def battery_history(store, source, mid):
    rows = store.recent(source, mid, 101)
    samples = [(milliseconds(row.get('observed_at')), row) for row in rows[:100]
               if row.get('source') == source and (row.get('mower') or {}).get('id') == mid]
    points, last_report = [], None
    for received, row in sorted((pair for pair in samples if pair[0] is not None), key=lambda pair:pair[0]):
        status_at = row.get('source_timestamp')
        if type(status_at) is not int or not 0 < status_at <= 8_640_000_000_000_000:
            status_at = None
        value = row.get('battery_percent')
        if not number(value, 0, 100):
            value = None
        limited = False
        if source == 'demo':
            detail = 'Saved example observation.'
        elif row.get('connected') is not True:
            detail, limited = 'Connection was unavailable at receipt.', True
        elif status_at is None or not -1000 <= received - status_at <= GAP_MS:
            detail, limited = 'Mower status time was missing or outside the freshness window.', True
        elif last_report is not None and status_at <= last_report:
            detail, limited = 'The mower status timestamp repeated or moved backwards.', True
        else:
            detail = 'Fresh cloud status at receipt.'

        source_gap = source == 'cloud' and not limited and last_report is not None and status_at - last_report > GAP_MS
        boundary = (not points or value is None or limited or source_gap or points[-1]['quality'] != 'recorded'
                    or received - points[-1]['x'] > GAP_MS)
        if source == 'cloud' and not limited:
            last_report = status_at
        points.append(point(received, value, boundary, detail if value is not None else 'Battery reading unavailable.',
                            limited, source_time_ms=status_at))
    return {'clock':'pc_receipt', 'series':[series('battery','Battery','%',points)], 'truncated':len(rows)>100}


def nearby_history(store, mid, serial):
    with store.connect() as db:
        rows = db.execute('SELECT payload FROM native_telemetry WHERE mower_id=? ORDER BY observed_at DESC,rowid DESC LIMIT ?',
                          (mid, CAPTURE_LIMIT + 1)).fetchall()
    payloads = [json.loads(raw) for (raw,) in reversed(rows[:CAPTURE_LIMIT])]
    captures = [payload['decoded'] for payload in payloads if capture_matches_mower(payload, serial)]
    channels = []
    for key, label, unit, group, field, getter in NEARBY:
        points = []
        for capture in captures:
            for index, sample in enumerate(capture['samples']):
                window = sample['read_windows'].get(getter) or {}
                received = milliseconds(window.get('observed_at'))
                data = sample[group]
                value = data.get(field)
                if received is None or window.get('result') != 0 or not number(value, -2_147_483_648, 2_147_483_647):
                    value = None
                limited = False
                detail = f"Getter reply received in {window.get('elapsed_ms',0):g} ms."
                if group == 'orientation' and (data.get('sensor_ok') is not True or data.get('imu_ready') is not True):
                    limited, detail = True, 'Orientation sensor or IMU readiness check was unavailable or false.'
                if group == 'position':
                    limited = data.get('reliable') is not True
                    if limited:
                        detail = 'Position reliability check was unavailable or false.'
                    if value is not None and value <= 0:
                        value = None
                if received is None:
                    received = milliseconds(sample['observed_at'])
                if received is None:
                    continue
                previous = points[-1] if points else None
                wrap = key == 'yaw' and previous and value is not None and previous['value'] is not None and abs(value-previous['value'])>180
                boundary = bool(index == 0 or not previous or received - previous['x'] > GAP_MS or wrap)
                points.append(point(received, value, boundary, detail if value is not None else 'Getter reading unavailable.', limited))
        channels.append(series(key,label,unit,points))
    return {'clock':'getter_receipt', 'series':channels, 'truncated':len(rows)>CAPTURE_LIMIT}

def epos_samples(archive, serial):
    archive=archive.resolve()
    try:
        candidates=nlargest(EPOS_SCAN_LIMIT+1, (path for path in archive.iterdir() if EPOS_CAPTURE_NAME.fullmatch(path.name)),
                            key=lambda path:path.name) if archive.is_dir() else []
    except OSError:
        raise ValueError('The saved EPOS capture archive is unavailable.') from None
    samples=[]
    seen=set()
    for path in candidates[:EPOS_SCAN_LIMIT]:
        try:
            if path.is_symlink() or path.resolve().parent!=archive or not path.is_file() or path.stat().st_size>=2*1024*1024:
                continue
            payload=path.read_bytes()
            fingerprint=sha256(payload).digest()
            if fingerprint in seen:
                continue
            record=json.loads(payload)
            if not isinstance(record,dict) or 'quality_queries' not in record:
                continue
            native=decode_capture(record,serial,legacy_quality=True)
            finished=milliseconds(native['read_at'])
            if finished is None:
                continue
            started=milliseconds(record.get('captured_at'))
            rows={row['name']:row for row in record['queries']+record['quality_queries']}
            observation=epos_observation(native)
        except (OSError,ValueError,LocationError,KeyError,TypeError,AttributeError):
            continue
        seen.add(fingerprint)
        samples.append((started,finished,rows,observation))
        if len(samples)>EPOS_CAPTURE_LIMIT:
            break
    truncated=len(candidates)>EPOS_SCAN_LIMIT or len(samples)>EPOS_CAPTURE_LIMIT
    return sorted(samples,key=lambda sample:sample[1])[-EPOS_CAPTURE_LIMIT:],truncated


def epos_history(store, serial):
    samples,truncated=epos_samples(store.path.parent/'locations',serial)
    declared=schema(quality=True)
    channels=[]
    for key,label,unit,getter,field in EPOS:
        states=None
        if unit=='state':
            output=declared[getter]['outputs'][0]
            states={'0':'no','1':'yes'} if output[1]=='bool' else quality_enum_names(getter,declared)
        points=[]
        for started,finished,rows,observation in samples:
            row=rows.get(getter) or {}
            observed=milliseconds(row.get('observed_at'))
            timed=started is not None and observed is not None and started<=observed<=finished
            value=row['values'][field]['value'] if row.get('result')==0 else None
            clocks={}
            if key=='gps_accuracy':
                value=observation['gps_accuracy_mm']
                clocks['receiver_fix_time_ms']=milliseconds(observation['gps_fix_at'])
            elif key=='local_accuracy':
                value=observation['local_accuracy_mm']
            if states is not None and value is not None:
                value=int(value) if str(int(value)) in states else None
            elif unit=='%' and value is not None and not 0<=value<=100:
                value=None
            if value is None:
                detail='Getter reading unavailable.'
            elif not timed:
                detail='Getter receipt time unavailable. Shown at capture completion.'
            else:
                detail='Getter reply from a saved nearby EPOS capture.'
            points.append(point(observed if timed else finished,value,True,detail,not timed,**clocks))
        channel=series(key,label,unit,sorted(points,key=lambda sample:sample['x']))
        if states is not None:
            channel['states']=states
        channels.append(channel)
    return {'clock':'getter_receipt','series':channels,'truncated':truncated}


def collector_history(store, serial, file_sha256, *, uploads=None, mower_id=None):
    archive = saved_logs(store, serial, file_sha256, uploads=uploads, mower_id=mower_id)
    saved = archive['file']
    result = {'clock':'native_elapsed', 'series':[], 'truncated':archive['truncated'],
              'files':archive['files'], 'file_sha256':saved['sha256'] if saved else None}
    if not saved or saved.get('source') not in ('verified_wifi_file_copy','authenticated_native_wifi') or saved.get('main_version') != VERSION:
        return result
    all_samples = saved['samples']
    samples = all_samples[-COLLECTOR_LIMIT:]
    offset = len(all_samples) - len(samples)
    ticks = [sample.get('ms_raw') for sample in samples]
    ordered = all(type(tick) is int and 0 <= tick <= 2**53-1 for tick in ticks) and all(a<b for a,b in zip(ticks,ticks[1:]))
    has_counter = saved.get('native_sequence_counter_present') is True
    breaks = {entry['record'] for entry in saved.get('counter_or_clock_breaks', [])}
    channels = []
    for key, label, field in COLLECTOR:
        points = []
        for index, (sample,tick) in enumerate(zip(samples,ticks)):
            previous = samples[index-1] if index else {}
            sequence, prior = sample.get('sc_raw'), previous.get('sc_raw')
            prior_tick = previous.get('ms_raw')
            boundary = (not has_counter or type(sequence) is not int or type(prior) is not int or sequence != prior+1
                        or type(tick) is not int or type(prior_tick) is not int or not 0 < tick-prior_tick <= GAP_MS
                        or offset+index in breaks)
            x = tick-ticks[0] if ordered else offset+index+1
            value = sample.get(field)
            detail = 'Verified file reading.' if has_counter else 'Verified file reading with sequence counter unavailable.'
            points.append(point(x, value if number(value,-360,360) else None, boundary, detail, raw_time_ms=tick))
        channels.append(series(key,label,'°',points))
    return {**result, 'clock':'native_elapsed' if ordered else 'record_order', 'series':channels,
            'truncated':result['truncated'] or offset>0}


def native_log_history(store, mid, serial, boot_session):
    from .collector_runs import history
    return history(store, mid, serial, boot_session)


def onboard_history(store, mid, boot_session):
    empty = {'clock':'boot_elapsed','series':[],'truncated':False,'boot_sessions':[],'boot_session':None,
             'boot_info':None,'boot_sampling':None}
    if not store.path.is_file():
        if boot_session is not None:
            raise ValueError('The selected mower has no saved onboard uploads.')
        return empty
    try:
        boots, selected, rows = store.boot_window(mid,boot_session,ONBOARD_BOOT_LIMIT,ONBOARD_RECORD_LIMIT)
        samples = [(receipt,parse_record(raw)) for _,receipt,raw in reversed(rows[:ONBOARD_RECORD_LIMIT])]
    except (sqlite3.Error, ProtocolError):
        raise ValueError('The saved onboard upload archive is unavailable.') from None
    if not selected:
        return empty

    device,session,_,next_raw,lost_raw,counters_uncertain = selected
    truncated_records = len(rows)>ONBOARD_RECORD_LIMIT
    previous_sequence = int(rows[-1][0],16) if truncated_records else -1
    first_tick = samples[0][1]['monotonic_ms'] if samples else 0
    elapsed = all(0<=row['monotonic_ms']-first_tick<=2**53-1 for _,row in samples)
    previous_tick = None
    timeline = []
    intervals = []
    sequence_gaps = unreceived = clock_breaks = pause_count = 0
    run_ms = longest_run_ms = longest_pause_ms = 0
    for index,(receipt,row) in enumerate(samples,1):
        tick,sequence = row['monotonic_ms'],row['sequence']
        missing = max(0,sequence-previous_sequence-1)
        boundary = True
        if previous_tick is not None:
            delta = tick-previous_tick
            if sequence != previous_sequence+1:
                sequence_gaps += 1
                unreceived += missing
            elif delta <= 0:
                clock_breaks += 1
            elif delta > GAP_MS:
                pause_count += 1
                longest_pause_ms = max(longest_pause_ms,delta)
            else:
                boundary = False
                intervals.append(delta)
                run_ms += delta
                longest_run_ms = max(longest_run_ms,run_ms)
        if boundary:
            run_ms = 0
        clocks = {'sequence':str(sequence),'boot_tick_ms':str(tick),'first_received_at':receipt}
        if missing:
            clocks['missing_sequences_before'] = str(missing)
        timeline.append((row,tick-first_tick if elapsed else index,boundary,clocks))
        previous_tick,previous_sequence = tick,sequence
    channels = [
        series(key,label,unit,[point(x,row[field]/scale,boundary,
            f"Raw onboard reading. Sequential acquisition span {row['acquisition_span_ms']} ms.", **clocks)
            for row,x,boundary,clocks in timeline])
        for key,label,unit,field,scale in ONBOARD
    ] if timeline else []
    next_sequence = int(next_raw,16)
    return {'clock':'boot_elapsed' if elapsed else 'boot_record_order','series':channels,
            'truncated':truncated_records or len(boots)>ONBOARD_BOOT_LIMIT,
            'boot_sessions':[{'id':(d+s).hex(),'last_upload_at':receipt} for d,s,receipt,*_ in boots[:ONBOARD_BOOT_LIMIT]],
            'boot_session':(device+session).hex(),
            'boot_sampling':{'adjacent_pairs':max(0,len(samples)-1),'cadence_pairs':len(intervals),
                'median_interval_ms':median(intervals) if intervals else None,'slowest_interval_ms':max(intervals,default=None),
                'longest_run_ms':longest_run_ms or None,'sequence_gaps':sequence_gaps,'unreceived_sequences':str(unreceived),
                'clock_breaks':clock_breaks,'pause_count':pause_count,
                'longest_pause_ms':str(longest_pause_ms) if pause_count else None,'pause_threshold_ms':GAP_MS},
            'boot_info':{'source_next_lower_bound':str(next_sequence),'source_lost_lower_bound':str(int(lost_raw,16)),
                         'unreceived_tail':str(max(0,next_sequence-previous_sequence-1)),
                         'counter_uncertainty_seen':bool(counters_uncertain)}}


def read_telemetry_history(store, snapshot, view, file_sha256, *, onboard_store=None, boot_session=None, collector_store=None):
    source, mower = snapshot['source'], snapshot['mower']
    mid = mower['id']
    if view == 'battery':
        data = battery_history(store, source, mid)
    elif view == 'onboard':
        data = onboard_history(onboard_store, mid, boot_session)
    else:
        serial = serial_number(mower.get('serial_number'))
        if serial is None:
            raise ValueError('The selected mower needs a verified account serial to show saved native readings.')
        if view=='native_logs':
            data=native_log_history(collector_store,mid,serial,boot_session)
        elif view=='nearby':
            data=nearby_history(store,mid,serial)
        elif view=='epos':
            data=epos_history(store,serial)
        else:
            data=collector_history(store,serial,file_sha256,uploads=collector_store,mower_id=mid)
    return {'mower_id':mid, 'source':source, 'view':view, **data}
