"""Bounded, allowlisted diagnostic export. Private free text is never copied."""
from datetime import datetime,timezone
import hashlib
import json
import math
import re

STATES={'OFF','IN_OPERATION','RESTRICTED','ERROR','FATAL_ERROR','ERROR_AT_POWER_UP','WAIT_POWER_UP','WAIT_UPDATING','WAIT_SAFETY_PIN','PENDING_START','STOPPED','PAUSED','UNKNOWN','NOT_APPLICABLE'}
ACTIVITIES={'UNKNOWN','NOT_APPLICABLE','MOWING','GOING_HOME','CHARGING','LEAVING','PARKED_IN_CS','STOPPED_IN_GARDEN'}
INACTIVE={'NONE','PLANNING_MOW','SEARCHING_FOR_SATELLITES','WAITING_FOR_LID_CLOSED','CHARGING','NO_WORK_AREA','NOT_ACTIVE','UNKNOWN'}
EVENTS={'baseline','activity','observation_gap','fault','fault_cleared','connection','charging','firmware','area_completed','satellite_search'}
COMMANDS={'Start','StartInWorkArea','ResumeSchedule','Pause','Park','ParkUntilNextSchedule','ParkUntilFurtherNotice','ScheduleException','ConfirmError','SetCalendar','SetArea','SetHeadlight','SetGlobalHeight','ResetBladeCounter'}


def number(value,low=0,high=1e18):
    return value if type(value) in (int,float) and math.isfinite(value) and low<=value<=high else None


def timestamp(value):
    try:
        if not isinstance(value,str) or len(value)>64:return None
        at=datetime.fromisoformat(value)
        return value if at.tzinfo is not None else None
    except ValueError:return None


def enum(value,allowed):return value if isinstance(value,str) and value in allowed else 'UNKNOWN'


def diagnostic_document(snapshot,observations,events,commands,messages):
    aliases={}
    def alias(value):
        if type(value) is not int or not 0<=value<=2147483647:return None
        if value not in aliases:aliases[value]='area-'+str(len(aliases)+1)
        return aliases[value]
    def status(raw):
        raw=raw if isinstance(raw,dict) else {}
        return {'state':enum(raw.get('state'),STATES),
                'activity':enum(raw.get('activity'),ACTIVITIES),
                'inactive_reason':enum(raw.get('inactive_reason'),INACTIVE),
                'error_code':number(raw.get('error_code'),0,0xffffffff),
                'error_confirmable':raw.get('error_confirmable') if type(raw.get('error_confirmable')) is bool else None,
                'area_alias':alias(raw.get('work_area_id'))}
    def observation(raw):
        if not isinstance(raw,dict) or not timestamp(raw.get('observed_at')):return None
        source_areas=raw.get('work_areas') if isinstance(raw.get('work_areas'),list) else []
        areas=[{'alias':alias(a.get('workAreaId')),'progress':number(a.get('progress'),0,100)} for a in source_areas[:100] if isinstance(a,dict)]
        return {'observed_at':raw['observed_at'],'source_timestamp':number(raw.get('source_timestamp')),
                'connected':raw.get('connected') if type(raw.get('connected')) is bool else None,
                'battery_percent':number(raw.get('battery_percent'),0,100),'status':status(raw.get('status')),'areas':areas}
    rows={}
    for raw in list(reversed(observations[:500]))+[snapshot]:
        result=observation(raw)
        if result:rows[result['observed_at']]=result
    clean_observations=sorted(rows.values(),key=lambda r:datetime.fromisoformat(r['observed_at']))[-500:]
    clean_events=[]
    for event in events[:200]:
        if not isinstance(event,dict) or event.get('kind') not in EVENTS or not timestamp(event.get('observed_at')):continue
        raw=event.get('data') or {};data={}
        for key in ('error_code','previous_error','seconds','duration_seconds'):
            if number(raw.get(key)) is not None:data[key]=raw[key]
        for key in ('across_gap','online'):
            if type(raw.get(key)) is bool:data[key]=raw[key]
        for key in ('first_observed','from'):
            if timestamp(raw.get(key)):data[key]=raw[key]
        for key in ('previous','current'):
            if isinstance(raw.get(key),dict):data[key]=status(raw[key])
        if 'area_id' in raw:data['area_alias']=alias(raw['area_id'])
        clean_events.append({'id':f'event-{len(clean_events)+1}','observed_at':event['observed_at'],'kind':event['kind'],'data':data})
    clean_commands=[]
    for command in commands[:100]:
        if not isinstance(command,dict) or not timestamp(command.get('created_at')):continue
        clean_commands.append({'id':f'command-{len(clean_commands)+1}','created_at':command['created_at'],
            'kind':enum(command.get('kind'),COMMANDS),
            'status':enum(command.get('status'),('preparing','submitting','not_sent','accepted','uncertain','rejected')),
            'http_status':number(command.get('http_status'),100,599)})
    message_rows=((messages or {}).get('data') or {}).get('messages') or []
    clean_messages=[{'code':number(m.get('code'),0,0xffffffff),'time':number(m.get('time')),
                     'severity':enum(m.get('severity'),('FATAL','ERROR','WARNING','INFO','DEBUG'))}
                    for m in message_rows[:100] if isinstance(m,dict)]
    model=(snapshot.get('mower') or {}).get('model') or ''
    payload={'schema_version':1,'created_at':datetime.now(timezone.utc).isoformat(),'source':snapshot['source'],
             'mower_alias':'mower-1','model_family':'440 iQ' if isinstance(model,str) and re.search(r'440\W*i[qQ]',model,re.I) else 'not_exported',
             'observations':clean_observations,'events':clean_events,'commands':clean_commands,'messages':clean_messages,
             'redaction':{'identifiers':'pseudonyms','coordinates':'excluded','free_text':'excluded','credentials':'excluded',
                          'timestamps':'raw status UTC ms; raw messages local s or ms; no timezone conversion'},
             'limits':{'observations':500,'events':200,'commands':100,'messages':100,'observations_truncated':len(observations)>500 or len(rows)>500,
                       'events_truncated':len(events)>200,'commands_truncated':len(commands)>100,'messages_truncated':len(message_rows)>100}}
    if payload['source'] not in ('demo','cloud'):raise ValueError('Only identified diagnostic sources can be exported.')
    raw=json.dumps(payload,separators=(',',':'),ensure_ascii=True,allow_nan=False)
    if len(raw.encode('utf-8'))>2*1024*1024:raise ValueError('This diagnostic export exceeds 2 MiB. Export observation history separately.')
    return {'format':'robomower-diagnostic-v1','payload_json':raw,'sha256':hashlib.sha256(raw.encode('utf-8')).hexdigest()}
