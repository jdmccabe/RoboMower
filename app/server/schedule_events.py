"""Persist explicitly scheduled parking and claim its one command atomically."""
from datetime import timedelta
import json
from uuid import uuid4

from .activity import stamp
from .commands import MAX_DURATION_MINUTES, SCHEDULE_EXCEPTION, exception_minute, request_id, validate_command
from .store import LATEST_SCHEDULE_EXCEPTION

MAX_PENDING = 100
LIST_LIMIT = 200
START_GRACE = timedelta(minutes=1)
MAX_LEAD = timedelta(days=366)
EVENT_FIELDS = ('start_at','end_at','reason','resume_policy','missed_start')


def window_problem(event, now):
    start, end = stamp(event['start_at']), stamp(event['end_at'])
    if now >= end: return 'The event window ended before parking could be requested.'
    if now < start: return 'The event start is still in the future.'
    if event['missed_start']=='skip' and now-start>START_GRACE:
        return 'The scheduled start was missed by more than one minute.'
    return None


def schedule_conflicts(events):
    conflicts = []
    latest_end, last_manual = None, None
    for event in events:
        if event['state']!='scheduled':
            continue
        if latest_end and event['start_at']<latest_end['end_at']:
            conflicts.append({'kind':'overlap','event_id':event['id'],'with_event_id':latest_end['id']})
        elif last_manual:
            conflicts.append({'kind':'manual_hold','event_id':event['id'],'with_event_id':last_manual['id']})
        if latest_end is None or latest_end['end_at']<event['end_at']:
            latest_end = event
        if event['resume_policy']=='manual':
            last_manual = event
    return conflicts


class ScheduleEvents:
    def __init__(self,store):
        self.store = store

    def list(self,mid):
        with self.store.connect() as db:
            db.execute('BEGIN')
            control = self.store.automation_control_in(db)
            rows = db.execute(
                'SELECT e.payload,e.state,c.payload FROM schedule_events e '
                'LEFT JOIN commands c ON c.id=e.command_id AND c.mower_id=e.mower_id WHERE e.mower_id=? '
                "ORDER BY CASE e.state WHEN 'scheduled' THEN 0 ELSE 1 END,"
                "CASE e.state WHEN 'scheduled' THEN e.start_ms ELSE -e.start_ms END,e.rowid DESC LIMIT ?",
                (mid,LIST_LIMIT+1)).fetchall()
        events=[]
        for payload,state,command in rows[:LIST_LIMIT]:
            operation=json.loads(command) if command else None
            events.append({**json.loads(payload),'state':state,'command':{
                key:operation.get(key) for key in ('id','status','message','verification','verification_error','submitted_at')
            } if operation else None})
        return {'events':events,'conflicts':schedule_conflicts(events),'automation':control,
                'history_truncated':len(rows)>LIST_LIMIT}

    def add(self,event_id,mid,values,now):
        request_id(event_id)
        if (not isinstance(values,dict) or set(values)!=set(EVENT_FIELDS) or
            values['missed_start'] not in ('skip','while_open')):
            raise ValueError('Choose start and end times and a missed-start policy.')
        validate_command(SCHEDULE_EXCEPTION,{key:values[key] for key in ('end_at','reason','resume_policy')} |
                         {'expected_exception_id':None})
        start, end = exception_minute(values['start_at']), exception_minute(values['end_at'])
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            existing = db.execute('SELECT mower_id,payload FROM schedule_events WHERE id=?',(event_id,)).fetchone()
            if existing:
                saved=json.loads(existing[1])
                if existing[0]!=mid or any(saved[key]!=values[key] for key in EVENT_FIELDS):
                    raise ValueError('This event ID belongs to a different schedule.')
                return
            if not timedelta(0)<start-now<=MAX_LEAD or not timedelta(0)<end-start<=timedelta(minutes=MAX_DURATION_MINUTES):
                raise ValueError('Choose a future start within 366 days and a window of up to 65,000 minutes.')
            event={**values,'id':event_id,'created_at':now.isoformat()}
            self.insert_in(db,mid,event)

    @staticmethod
    def insert_in(db,mid,event):
        start_ms=int(stamp(event['start_at']).timestamp()*1000)
        end_ms=int(stamp(event['end_at']).timestamp()*1000)
        if db.execute("SELECT 1 FROM schedule_events WHERE mower_id=? AND state='scheduled' "
                      'AND start_ms<? AND end_ms>? LIMIT 1',(mid,end_ms,start_ms)).fetchone():
            raise ValueError('This window overlaps a scheduled event for the mower.')
        if db.execute("SELECT COUNT(*) FROM schedule_events WHERE mower_id=? AND state='scheduled'",(mid,)).fetchone()[0]>=MAX_PENDING:
            raise ValueError('Cancel an upcoming event before adding more than 100.')
        db.execute('INSERT INTO schedule_events(id,mower_id,start_ms,end_ms,state,payload) VALUES(?,?,?,?,?,?)',
                   (event['id'],mid,start_ms,end_ms,'scheduled',json.dumps(event)))

    def cancel(self,event_id,mid,now):
        request_id(event_id)
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT state,payload FROM schedule_events WHERE id=? AND mower_id=?',(event_id,mid)).fetchone()
            if not row: raise ValueError('Scheduled event not found for this mower.')
            state,payload=row
            if state=='cancelled': return
            if state!='scheduled': raise ValueError('This event has already been processed. Check its outcome.')
            event=json.loads(payload)
            event.update(resolved_at=now.isoformat(),message='Cancelled before submission.')
            db.execute("UPDATE schedule_events SET state='cancelled',payload=? WHERE id=?",(json.dumps(event),event_id))

    def claim_due(self,mower_ids,now):
        if not mower_ids: return None
        placeholders=','.join('?' for _ in mower_ids)
        query=('SELECT id,mower_id,payload FROM schedule_events WHERE state=\'scheduled\' AND start_ms<=? '
               f'AND mower_id IN ({placeholders}) ORDER BY start_ms,rowid LIMIT 1')
        args=(int(now.timestamp()*1000),*mower_ids)
        with self.store.connect() as db:
            if not db.execute(query,args).fetchone(): return None
            db.execute('BEGIN IMMEDIATE')
            control = self.store.automation_control_in(db)
            if control['paused']: return None
            row=db.execute(query,args).fetchone()
            if not row: return None
            event_id,mid,payload=row
            event=json.loads(payload)
            event['resolved_at']=now.isoformat()
            weather=event.get('weather')
            problem=window_problem(event,now)
            if weather and not problem:
                if not self.store.weather_rule_current_in(db,mid,weather['rule_revision']):
                    problem='The weather rule changed before the event started.'
                elif control['revision']!=weather['automation_revision']:
                    problem='Automation settings changed after the forecast check.'
            if problem:
                event['message']=problem
                db.execute("UPDATE schedule_events SET state='skipped',payload=? WHERE id=?",(json.dumps(event),event_id))
                return None
            last=db.execute(f'SELECT id {LATEST_SCHEDULE_EXCEPTION}',(mid,)).fetchone()
            params={key:event[key] for key in ('end_at','reason','resume_policy')}
            params['expected_exception_id']=last[0] if last else None
            command={'id':str(uuid4()),'kind':SCHEDULE_EXCEPTION,'params':params,'mower_id':mid,
                     'scheduled_event_id':event_id,'automation_revision':control['revision'],
                     'created_at':now.isoformat(),'status':'preparing',
                     'message':'Checking current mower status.','verification':None}
            if weather:
                command['weather_rule_revision']=weather['rule_revision']
            claimed,operation=self.store.claim_command_in(db,command)
            if not claimed: raise RuntimeError('Scheduled request ID was already claimed.')
            db.execute("UPDATE schedule_events SET state='claimed',command_id=?,payload=? WHERE id=?",
                       (operation['id'],json.dumps(event),event_id))
            return event,operation
