"""History projection of durable native uploads, joined by verified recording segment and cycle."""
from statistics import median
from .collector_run_quality import summarize
from .collector_cadence import within_interval


CHANNELS = (
    ('roll','Roll','Â°','orientation','roll_tenths',10),
    ('pitch','Pitch','Â°','orientation','pitch_tenths',10),
    ('yaw','Yaw','Â°','orientation','yaw_tenths',10),
    ('slope','Reported slope','Â°','slope','tenths',10),
    ('speed','Drive speed','mm/s','motion','speed_mm_s',1),
    ('blade_rpm','Measured blade speed','rpm','blade','measured_rpm',1),
    ('blade_state','Blade running state','state','blade_state','running_state',1),
    ('state','Mower state','state','state','value',1),
    ('activity','Mower activity','state','activity','value',1),
    ('error','Error code','code','error','value',1),
    ('x','Local east position','mm','position','x_mm',1),
    ('y','Local north position','mm','position','y_mm',1),
    ('heading','Position heading','Â°','position','heading_tenths',10),
    ('accuracy','Reported horizontal accuracy','mm','position','accuracy_xy_mm',1),
    ('position_ready','Position ready','state','ready','value',1),
    ('position_reliable','Position reliable','state','reliable','value',1),
    ('position_trusted','Position trusted','state','trusted','value',1),
)

# Covers over an hour at 2.5 seconds and over two hours at 5 seconds.
MAX_HISTORY_SAMPLES = 2048


def history(store, mower_id, serial, selected):
    empty = dict(clock='boot_elapsed',series=[],truncated=False,boot_sessions=[],boot_session=None,
                 boot_info=None,boot_sampling=None,delivery=None,run_quality=None)
    if store is None:
        return empty
    sessions, chosen, rows = store.boot_window(mower_id, serial, selected, limit=MAX_HISTORY_SAMPLES)
    if not chosen:
        return empty
    session_samples = next((session['samples'] for session in sessions if session['id']==chosen), None)
    truncated = len(rows)>MAX_HISTORY_SAMPLES
    predecessor = rows[0][0] if truncated else None
    rows = rows[-MAX_HISTORY_SAMPLES:]
    quality = summarize(rows, truncated=truncated)
    nominal = quality['inferred_interval_ms']
    threshold = nominal * 3 // 2
    ticks = [row['ms_raw'] for row,_,_ in rows]
    ordered = all(a<b for a,b in zip(ticks,ticks[1:]))
    intervals, gaps, missing, clocks, cadence = [], 0, 0, 0, 0
    boundaries = []
    prior = predecessor
    for index, (row, _, _) in enumerate(rows):
        boundary = True
        if index:
            delta, cycles = row['ms_raw']-prior['ms_raw'], row['cycle']-prior['cycle']
            if cycles != 1:
                gaps += 1
                missing += max(0, cycles-1)
            if delta<=0:
                clocks += 1
            else:
                intervals.append(delta)
            if cycles==1 and within_interval(delta, nominal):
                cadence += 1
            boundary = cycles!=1 or not within_interval(delta, nominal) or not row['complete'] or not prior['complete']
        elif prior:
            # The predecessor is outside the chart. Preserve evidence of lost
            # sequence numbers, without counting an extra interval.
            cycles = row['cycle'] - prior['cycle']
            if cycles != 1:
                gaps += 1
                missing += max(0, cycles-1)
        boundaries.append(boundary)
        prior = row
    channels = []
    for key, label, unit, group, field, divisor in CHANNELS:
        points = []
        for index, ((row, at, digest), boundary) in enumerate(zip(rows,boundaries)):
            readings = row['readings']
            value = readings.get(group,{}).get(field)
            limited = False
            detail = 'Authenticated saved native file; recording-segment/cycle identity recorded.'
            if group in ('orientation','slope'):
                limited = readings.get('sensor_ok',{}).get('value') != 1
                if limited:
                    detail = 'Orientation sensor readiness was false or unavailable.'
            if group=='position':
                limited = any(readings.get(flag,{}).get('value') != 1 for flag in ('ready','reliable','trusted'))
                if limited:
                    detail = 'Position readiness, reliability or trust was false or unavailable.'
                if key=='accuracy' and value is not None and value<=0:
                    value = None
            if not row['complete']:
                detail += ' This source sample is incomplete; absent readings stay unavailable.'
            if key in ('yaw','heading') and points and value is not None and points[-1]['value'] is not None:
                boundary = boundary or abs(value/divisor-points[-1]['value'])>180
            points.append(dict(x=row['ms_raw']-ticks[0] if ordered else index+1,
                               value=value/divisor if value is not None else None,
                               break_before=bool(index==0 or boundary),
                               quality='missing' if value is None else 'limited' if limited else 'recorded', detail=detail,
                               raw_time_ms=row['ms_raw'], sequence=str(row['cycle']), boot_tick_ms=str(row['ms_raw']),
                               first_received_at=at, file_sha256=digest))
        channels.append(dict(key=key,label=label,unit=unit,points=points))
    longest = current = 0
    for index in range(1,len(rows)):
        step = ticks[index]-ticks[index-1]
        current = current+step if not boundaries[index] else 0
        longest = max(longest,current)
    return dict(clock='boot_elapsed' if ordered else 'boot_record_order',series=channels,
                run_quality=quality,
                truncated=truncated or len(sessions)>=30,boot_sessions=sessions,boot_session=chosen,boot_info=None,
                boot_sampling=dict(adjacent_pairs=max(0,len(rows)-1),cadence_pairs=cadence,
                    median_interval_ms=median(intervals) if intervals else None,slowest_interval_ms=max(intervals,default=None),
                    longest_run_ms=longest,sequence_gaps=gaps,unreceived_sequences=str(missing),clock_breaks=clocks,
                    pause_count=sum(step>threshold for step in intervals),longest_pause_ms=str(max((s for s in intervals if s>threshold),default=0)),pause_threshold_ms=threshold),
                delivery=dict(source='authenticated_native_wifi',files_in_window=len({digest for _,_,digest in rows}),
                              samples_in_window=len(rows),samples_in_session=session_samples,window_truncated=truncated,
                              incomplete_samples=sum(not row['complete'] for row,_,_ in rows),
                              absolute_time_qualified=False,terrain_qualified=False,cutting_credit=False))
