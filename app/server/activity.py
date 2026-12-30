"""Observed transitions, never guessed physical events or automatic mower actions."""
from datetime import datetime, timezone
import json
import uuid
from .stop_trace import warnings

GAP_SECONDS=180
SEARCH_SECONDS=600
INCIDENT_CODES={9:('trapped','Trapped'),16:('dock','Stuck in charging station'),148:('collision','Chassis collision')}


def stamp(value):
    try:
        result=datetime.fromisoformat(value)
        if result.tzinfo is None:raise ValueError()
        return result
    except (ValueError,TypeError):raise ValueError('Activity observations require a timestamp with timezone.') from None


def state(snapshot):
    return {key:snapshot.get(key) for key in ('observed_at','source_timestamp','connected','status','work_areas','battery_percent')}


def recovery_context(snapshot):
    capabilities = snapshot.get('capabilities') or {}
    return {'connected':snapshot.get('connected'), 'battery_percent':snapshot.get('battery_percent'),
            'can_confirm_error':capabilities.get('canConfirmError')}


def contiguous_report_gap(reported, window, now):
    if type(reported) is not int or reported <= 0:
        return None
    report_gap = reported - window['last_report_timestamp']
    receipt_gap = (now - stamp(window['last_observed'])).total_seconds()
    if 0 <= report_gap <= GAP_SECONDS * 1000 and 0 <= receipt_gap <= GAP_SECONDS:
        return report_gap
    return None


def search_window(current, previous, window, now):
    reported = current['source_timestamp']
    reason = (current.get('status') or {}).get('inactive_reason')
    if current['connected'] is not True or reason != 'SEARCHING_FOR_SATELLITES' or type(reported) is not int or reported <= 0:
        return None
    if window and (report_gap := contiguous_report_gap(reported, window, now)) is not None:
        if report_gap:
            window.update(last_report_timestamp=reported, last_observed=current['observed_at'])
        return window
    if previous and reported == previous['source_timestamp']:
        return None
    return {'first_report_timestamp': reported, 'last_report_timestamp': reported,
            'first_observed': current['observed_at'], 'last_observed': current['observed_at'], 'alerted': False}


def search_detail(window, outcome='last_report_searching', closure=None):
    timing = {key:window[key] for key in ('first_observed','last_observed','first_report_timestamp','last_report_timestamp')}
    return {**timing, 'duration_seconds':(window['last_report_timestamp']-window['first_report_timestamp'])/1000,
            'outcome':outcome, 'closure_observed_at':closure,
            'note':'Vendor search reports span this interval. Outage onset and location are unknown.'}


def fault_report(current, now):
    code = (current.get('status') or {}).get('error_code')
    reported = current['source_timestamp']
    if current['connected'] is not True or type(code) is not int or not 0 <= code <= 2_147_483_647:
        return None
    if type(reported) is not int or reported <= 0 or not -1000 <= int(now.timestamp()*1000)-reported <= GAP_SECONDS*1000:
        return None
    return {'code':code,'last_report_timestamp':reported,'last_observed':current['observed_at']}


def incident_detail(episode, outcome='active_at_last_report', closure=None):
    return {**{k:v for k,v in episode.items() if k!='event_id'},
            'observed_span_seconds':(episode['last_report_timestamp']-episode['first_report_timestamp'])/1000,
            'outcome':outcome,'closure_observed_at':closure}


def observe_fault_episode(db, mid, current, now, cursor, event):
    previous, episode = cursor.get('fault_report'), cursor.get('fault_episode')
    report = fault_report(current,now)
    gap = (contiguous_report_gap(report['last_report_timestamp'],previous,now)
           if report and previous and not previous.get('interrupted') else None)
    if report and previous and report['last_report_timestamp'] <= previous['last_report_timestamp']:
        if gap == 0 and report['code'] == previous['code']:
            return previous, episode
        report, gap = None, None

    if episode:
        if gap and report['code'] == episode['code']:
            episode = {**episode,**report}
            detail = incident_detail(episode)
        else:
            outcome = ('reported_cleared' if report['code']==0 else 'different_error') if gap else 'observation_gap'
            detail = incident_detail(episode,outcome,current['observed_at'])
        db.execute("UPDATE activity_events SET payload=json_set(payload,'$.data',json(?)) "
                   "WHERE id=? AND source='cloud' AND mower_id=?", (json.dumps(detail),episode['event_id'],mid))
        if detail['outcome'] == 'active_at_last_report':
            return report, episode
        episode = None

    if report and report['code'] in INCIDENT_CODES and (not previous or report['code'] != previous['code']):
        kind,label = INCIDENT_CODES[report['code']]
        episode = {**report,'incident_type':kind,'first_report_timestamp':report['last_report_timestamp'],
                   'first_observed':report['last_observed'],'beginning':'transition_observed' if gap else 'active_when_first_seen'}
        episode['event_id'] = event('fault_episode',f'Reported {label.lower()} episode',**incident_detail(episode))
    if report is None and previous:
        previous = {**previous,'interrupted':True}
    return report or previous, episode


class ActivityLog:
    def __init__(self,store):self.store=store

    def observe_wifi(self, snapshot, tail, now):
        """Keep the Wi-Fi cursor separate. Never advance the cloud report or infer a STOP input."""
        if not tail or snapshot['source'] != 'cloud':
            return
        mid = snapshot['mower']['id']
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute("SELECT payload FROM activity_cursors WHERE source='wifi' AND mower_id=?",(mid,)).fetchone()
            prior = json.loads(row[0]) if row else None
            if prior and tail['earliest_ms'] <= prior['latest_ms']:
                return
            report = fault_report(snapshot,now)
            # A delayed file predating a different cloud report is history only.
            # Don't let it suppress a subsequent, genuinely new Wi-Fi fault.
            if report and report['last_report_timestamp']>tail['latest_ms'] and report['code']!=tail['error']:
                return
            def block(value):
                return value['error'] if value and value['state']==8 and value['error']>0 else None
            code = block(tail)
            if code == block(prior):
                tail = dict(tail,notified=bool(prior and prior.get('notified')))
            else:
                notice = bool(code and not (report and report['code']==code))
                tail = dict(tail,notified=notice)
                title = (f'Wi-Fi recorded error {code} · Physical STOP unknown' if code else
                         'Wi-Fi fault report changed · Clearance unverified')
                cloud = {k:v for k,v in state(snapshot).items() if k!='work_areas'}
                payload = dict(id=str(uuid.uuid4()),source='cloud',mower_id=mid,observed_at=now.isoformat(),
                               source_timestamp=None,kind='wifi_fault',category='fault',notice=notice,
                               title=title,read_at=None,data=dict(previous=prior,wifi=tail,
                               last_cloud=cloud,cloud_fresh=report is not None))
                db.execute('INSERT INTO activity_events(id,source,mower_id,observed_at,notice,payload) VALUES(?,?,?,?,?,?)',
                           (payload['id'],'cloud',mid,payload['observed_at'],int(notice),json.dumps(payload)))
            db.execute("INSERT OR REPLACE INTO activity_cursors(source,mower_id,payload) VALUES('wifi',?,?)",
                       (mid,json.dumps(tail)))

    def observe(self,snapshot):
        source,mid=snapshot['source'],snapshot['mower']['id']
        if source not in ('demo','cloud'):raise ValueError('Unknown activity source.')
        current=state(snapshot);now=stamp(current['observed_at'])
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT payload FROM activity_cursors WHERE source=? AND mower_id=?',(source,mid)).fetchone()
            cursor=json.loads(row[0]) if row else None
            previous=cursor['previous'] if cursor else None
            if previous and now<=stamp(previous['observed_at']):return
            status=current.get('status') or {};old=(previous or {}).get('status') or {}
            gap=previous and (now-stamp(previous['observed_at'])).total_seconds()>GAP_SECONDS
            recovery = {'current':status, 'recovery_context':recovery_context(snapshot)}

            def event(kind,title,category='activity',notice=False,**data):
                payload={'id':str(uuid.uuid4()),'source':source,'mower_id':mid,'observed_at':current['observed_at'],
                         'source_timestamp':current['source_timestamp'],'kind':kind,'title':title,'category':category,
                         'notice':notice,'data':data,'read_at':None}
                db.execute('INSERT INTO activity_events(id,source,mower_id,observed_at,notice,payload) VALUES(?,?,?,?,?,?)',
                           (payload['id'],source,mid,payload['observed_at'],int(notice),json.dumps(payload)))
                return payload['id']

            if not previous:event('baseline','First observed state',current=status)
            else:
                if gap:event('observation_gap','Observation gap; intervening activity unknown',
                             **{'from':previous['observed_at'],'seconds':(now-stamp(previous['observed_at'])).total_seconds()})
                if any(status.get(k)!=old.get(k) for k in ('state','activity','inactive_reason','work_area_id')):
                    event('activity','Reported state or activity changed',previous=old,across_gap=bool(gap),**recovery)
                if type(current['connected']) is bool and type(previous['connected']) is bool and current['connected']!=previous['connected']:
                    event('connection','Cloud reports mower online' if current['connected'] else 'Cloud reports mower offline',
                          'connection',True,online=current['connected'],across_gap=bool(gap))
                if status.get('activity')=='CHARGING' and old.get('activity')!='CHARGING':
                    event('charging','Mower reports charging','charging',True,across_gap=bool(gap))
                if status.get('state')=='WAIT_UPDATING' and old.get('state')!='WAIT_UPDATING':
                    event('firmware','Mower reports waiting for an update','firmware',True,across_gap=bool(gap))
                before={a.get('workAreaId'):a for a in previous.get('work_areas') or []}
                if not gap:
                    for area in current.get('work_areas') or []:
                        prior=before.get(area.get('workAreaId')) or {};progress=prior.get('progress')
                        if type(progress) in (int,float) and 0<=progress<100 and area.get('progress')==100:
                            event('area_completed','Reported area progress reached 100%','completion',True,
                                  area_id=area.get('workAreaId'),area_name=area.get('name'),
                                  note='Reported progress, not independently verified cutting coverage.')
            prior_search = (cursor or {}).get('satellite_search') or {}
            prior_report = prior_search.get('last_report_timestamp')
            search = search_window(current, previous, prior_search, now)
            saved_id = prior_search.get('event_id')
            if saved_id and (search is not prior_search or search['last_report_timestamp'] != prior_report):
                # Update only the payload, preserving the original alert time and inbox state.
                identity = (saved_id,source,mid)
                row = db.execute('SELECT payload FROM activity_events WHERE id=? AND source=? AND mower_id=?',identity).fetchone()
                if row:
                    payload = json.loads(row[0])
                    if search is prior_search:
                        payload['data'] = search_detail(search)
                    else:
                        reason = status.get('inactive_reason')
                        cleared = (current['connected'] is True and isinstance(reason,str) and reason and
                                   reason != 'SEARCHING_FOR_SATELLITES' and
                                   bool(contiguous_report_gap(current['source_timestamp'],prior_search,now)))
                        outcome = 'search_state_cleared' if cleared else 'observation_discontinuity'
                        payload['data'] = search_detail(prior_search,outcome,current['observed_at'])
                    db.execute('UPDATE activity_events SET payload=? WHERE id=? AND source=? AND mower_id=?',
                               (json.dumps(payload),*identity))
            if search and not search['alerted']:
                detail = search_detail(search)
                if detail['duration_seconds'] > SEARCH_SECONDS:
                    search['event_id'] = event('satellite_search','Satellite search observed for over 10 minutes',
                                               'satellite',True,**detail)
                    search['alerted'] = True
            saved={'previous':current,'satellite_search':search}
            if source == 'cloud':
                prior = (cursor or {}).get('fault_report')
                report = fault_report(current,now)
                newer = report and (not prior or report['last_report_timestamp'] > prior['last_report_timestamp'])
                if newer and report['code'] != (prior or {}).get('code',0):
                    before = {k:v for k,v in (previous or {}).items() if k!='work_areas'}
                    context = dict(before=before,across_gap=bool(gap or (prior or {}).get('interrupted')),**recovery)
                    code = report['code']
                    if code:
                        wifi = db.execute("SELECT payload FROM activity_cursors WHERE source='wifi' AND mower_id=?",(mid,)).fetchone()
                        tail = json.loads(wifi[0]) if wifi else {}
                        seen_wifi = (tail.get('notified') and tail.get('error')==code and
                                     0 <= now.timestamp()*1000-tail['earliest_ms'] <= GAP_SECONDS*1000)
                        event('fault',f'Mower reports error {code}','fault',not seen_wifi,error_code=code,**context)
                    else:
                        event('fault_cleared','Reported error cleared',previous_error=prior['code'],**context)
                orders = [json.loads(row[0]) for row in db.execute(
                    'SELECT payload FROM commands WHERE mower_id=? ORDER BY rowid DESC LIMIT 20',(mid,))]
                ordered = not prior or (type(current['source_timestamp']) is int and
                                        current['source_timestamp'] > prior['last_report_timestamp'])
                alerts = warnings(snapshot, orders) if ordered else None
                seen = (cursor or {}).get('return_notices', {})
                if alerts is not None:
                    for key,(token,message) in alerts.items():
                        if seen.get(key) != token:
                            event('return_'+key,message,'fault',True,**recovery)
                    seen = {key:item[0] for key,item in alerts.items()}
                saved['return_notices'] = seen
                saved['fault_report'],saved['fault_episode'] = observe_fault_episode(db,mid,current,now,cursor or {},event)
            db.execute('INSERT INTO activity_cursors(source,mower_id,payload) VALUES(?,?,?) '
                       'ON CONFLICT(source,mower_id) DO UPDATE SET payload=excluded.payload',(source,mid,json.dumps(saved)))

    def list(self,source,mid,limit=200):
        with self.store.connect() as db:
            rows=db.execute('SELECT payload,read_at FROM activity_events WHERE source=? AND mower_id=? ORDER BY rowid DESC LIMIT ?',
                            (source,mid,limit)).fetchall()
            unread=db.execute('SELECT COUNT(*) FROM activity_events WHERE source=? AND mower_id=? AND notice=1 AND read_at IS NULL',
                              (source,mid)).fetchone()[0]
            total=db.execute('SELECT COUNT(*) FROM activity_events WHERE source=? AND mower_id=?',(source,mid)).fetchone()[0]
        return {'source':source,'mower_id':mid,'events':[{**json.loads(r[0]),'read_at':r[1]} for r in rows],
                'unread':unread,'total':total,'limit':limit,'gap_threshold_seconds':GAP_SECONDS}

    def satellite_searches(self,mid,limit):
        return self._episode_events(mid,'satellite_search',limit)

    def fault_episodes(self,mid,limit):
        return self._episode_events(mid,'fault_episode',limit)

    def _episode_events(self,mid,kind,limit):
        with self.store.connect() as db:
            rows = db.execute("SELECT payload FROM activity_events WHERE source='cloud' AND mower_id=? "
                              "AND json_extract(payload,'$.kind')=? ORDER BY rowid DESC LIMIT ?",
                              (mid,kind,limit)).fetchall()
        return [json.loads(row[0]) for row in rows]

    def acknowledge(self,source,mid,ids):
        self.validate_ids(ids)
        at=datetime.now(timezone.utc).isoformat()
        with self.store.connect() as db:
            for value in ids:db.execute('UPDATE activity_events SET read_at=? WHERE id=? AND source=? AND mower_id=? AND read_at IS NULL',
                                       (at,value,source,mid))

    @staticmethod
    def validate_ids(ids):
        if not isinstance(ids,list) or len(ids)>200:raise ValueError('Select up to 200 notices.')
        try:
            if any(str(uuid.UUID(value))!=value for value in ids):raise ValueError()
        except (ValueError,TypeError,AttributeError):raise ValueError('Invalid notice ID.') from None

    def claim_desktop(self,source,mid,ids):
        self.validate_ids(ids);claimed=[];at=datetime.now(timezone.utc).isoformat()
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            for value in ids:
                change=db.execute('UPDATE activity_events SET desktop_at=? WHERE id=? AND source=? AND mower_id=? '
                                  'AND notice=1 AND read_at IS NULL AND desktop_at IS NULL',(at,value,source,mid))
                if change.rowcount:claimed.append(value)
        return claimed

    def jobs(self,source,mid):
        result=self.list(source,mid,2000);jobs=[];active=None
        with self.store.connect() as db:
            cursor=db.execute('SELECT payload FROM activity_cursors WHERE source=? AND mower_id=?',(source,mid)).fetchone()
        last=json.loads(cursor[0])['previous']['observed_at'] if cursor else None
        for event in reversed(result['events']):
            data=event['data'];kind=event['kind']
            if kind=='observation_gap' and active:
                active.update(last_observed_at=data['from'],end_reason='Observation gap',open=False);jobs.append(active);active=None
            if kind not in ('baseline','activity'):continue
            status=data.get('current') or {};mowing=status.get('activity')=='MOWING'
            if active and mowing and active['area_id']!=status.get('work_area_id'):
                active.update(last_observed_at=event['observed_at'],end_reason='Changed work area',open=False)
                jobs.append(active);active=None
            if active and not mowing:
                active.update(last_observed_at=event['observed_at'],end_reason=status.get('activity') or status.get('state') or 'Unknown',open=False)
                jobs.append(active);active=None
            if mowing and not active:
                active={'id':event['id'],'first_observed_at':event['observed_at'],'last_observed_at':event['observed_at'],
                        'area_id':status.get('work_area_id'),'open':True,'start_known':kind!='baseline' and not data.get('across_gap'),
                        'end_reason':None}
        if active:active['last_observed_at']=last;jobs.append(active)
        return {'source':source,'mower_id':mid,'jobs':list(reversed(jobs)),'event_limit':2000,
                'truncated':result['total']>2000,'note':'Observed mowing windows, not exact runtimes or proof of completed cutting. Gaps end a window.'}
