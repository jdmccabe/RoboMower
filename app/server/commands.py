"""Fixed cloud operations. No caller-supplied URL, method, mower or RPC."""
from datetime import timedelta
from uuid import UUID
import math
import re

from .service_imports import identifier
from .validation import integer
from .calendar_data import normalize_tasks
from .activity import stamp
from .mowing_profiles import PROFILE_COMMANDS, profile_command_plan, scoped_fingerprint, validate_profile_command
from .stay_out_zones import checked_zone, zone_id
from . import maintenance_point

TIMED = {'Start', 'Park', 'StartInWorkArea'}
SCHEDULE_EXCEPTION = 'ScheduleException'
PARK_ACTIONS = {'Park', 'ParkUntilNextSchedule', 'ParkUntilFurtherNotice', SCHEDULE_EXCEPTION}
ACTIONS = TIMED | PARK_ACTIONS | {'Pause', 'ResumeSchedule', maintenance_point.KIND}
PARK_DOCK_PHASES = {'docked', 'charging'}
PARK_OBSERVATION_SECONDS = 180
PARK_CLOCK_SKEW_MS = 1000
EDITORS={'SetCalendar','SetArea','SetHeadlight','SetGlobalHeight'}
AREA_FIELDS={'cuttingHeight','enable','name','orientation','orientationShift'}
LIGHT_MODES={'ALWAYS_ON','ALWAYS_OFF','EVENING_ONLY','EVENING_AND_NIGHT'}
MAX_DURATION_MINUTES = 65000
NORMAL_RESTRICTIONS = ('NONE','WEEK_SCHEDULE','SENSOR','DAILY_LIMIT','FROST',
                       'ALL_WORK_AREAS_COMPLETED','WORK_AREA_ABANDONED')

def blade_seconds(value):
    return value if type(value) in (int,float) and 0<=value<=1e12 and math.isfinite(value) else None


def request_id(value):
    try:
        if str(UUID(value)) != value: raise ValueError()
    except (ValueError, TypeError, AttributeError):
        raise ValueError('A new command needs a valid request ID.') from None
    return value


def exception_minute(value):
    if not isinstance(value,str) or not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:00\.000Z',value):
        raise ValueError('Choose a valid time for the schedule exception.')
    return stamp(value)


def validate_command(kind, params):
    if not isinstance(params, dict): raise ValueError('Invalid command parameters.')
    fields=set(params)
    if kind in ('SetArea','StartInWorkArea','SetStayOutZone') and 'expected_installation_revision' in fields:
        revision=params['expected_installation_revision']
        if not isinstance(revision,str) or not re.fullmatch(r'[0-9a-f]{64}',revision):
            raise ValueError('Reload the current installation before changing its work area.')
        fields.remove('expected_installation_revision')
    if kind=='SetStayOutZone':
        if fields!={'zone_id','enabled','expected_enabled','expected_name'}:
            raise ValueError('Reload the selected zone before changing it.')
        zone_id(params['zone_id'])
        if (type(params['enabled']) is not bool or type(params['expected_enabled']) is not bool
            or not isinstance(params['expected_name'],str) or len(params['expected_name'])>512):
            raise ValueError('A typed current zone state and name are required.')
        return params
    if kind == SCHEDULE_EXCEPTION:
        if (set(params) != {'end_at','resume_policy','reason','expected_exception_id'}
            or params['resume_policy'] not in ('timed','manual')
            or params['reason'] not in ('event','maintenance','weather','other')):
            raise ValueError('Choose a reason, end time and resume policy for the exception.')
        exception_minute(params['end_at'])
        if params['expected_exception_id'] is not None: request_id(params['expected_exception_id'])
        return params
    if kind=='ResetBladeCounter':
        if (set(params)!={'expected_seconds','confirm_blades_changed'} or params.get('confirm_blades_changed') is not True
            or blade_seconds(params.get('expected_seconds')) is None or params['expected_seconds']<=0):
            raise ValueError('Confirm the blade change and review the reported counter before resetting it.')
        return params
    if kind in PROFILE_COMMANDS:
        return validate_profile_command(kind,params)
    if kind in EDITORS:
        keys={'SetCalendar':{'tasks','area_id','expected_fingerprint'},'SetArea':{'area_id','changes','expected'},
              'SetHeadlight':{'mode','expected_mode'},'SetGlobalHeight':{'height','expected_height'}}[kind]
        if fields!=keys: raise ValueError('The editor has missing or unsupported parameters.')
        if kind in ('SetCalendar','SetArea') and params['area_id'] is not None: integer(params['area_id'],0,2147483647,'Work area ID')
        if kind=='SetCalendar':
            normalize_tasks(params['tasks'],params['area_id'])
            value=params['expected_fingerprint']
            if not isinstance(value,str) or len(value)!=64 or any(c not in '0123456789abcdef' for c in value):
                raise ValueError('Reload the schedule before saving it.')
        if kind=='SetArea':
            integer(params['area_id'],0,2147483647,'Work area ID')
            changes,expected=params['changes'],params['expected']
            if not isinstance(changes,dict) or not changes or set(changes)-AREA_FIELDS or not isinstance(expected,dict) or set(expected)!=set(changes):
                raise ValueError('Choose supported fields and reload their current values before saving.')
            for field,value in changes.items():
                if field=='name':
                    if not isinstance(value,str) or not value.strip() or len(value)>32: raise ValueError('Area name must have 1 to 32 characters.')
                elif field=='enable':
                    if type(value) is not bool: raise ValueError('Area enable state must be a boolean.')
                else: integer(value,0,100 if field=='cuttingHeight' else 1800,field)
        if kind=='SetHeadlight' and (not isinstance(params['mode'],str) or not isinstance(params['expected_mode'],str)
                                    or params['mode'] not in LIGHT_MODES or params['expected_mode'] not in LIGHT_MODES):
            raise ValueError('Unsupported headlight mode.')
        if kind=='SetGlobalHeight':
            integer(params['height'],1,9,'Global height level');integer(params['expected_height'],1,9,'Previous height level')
        return params
    if kind not in ACTIONS | {'ConfirmError'}: raise ValueError('Unsupported command.')
    expected = ({'minutes', 'area_id'} if kind == 'StartInWorkArea' else {'minutes'}) if kind in TIMED else {'error_code'} if kind == 'ConfirmError' else set()
    if fields != expected: raise ValueError('The command has missing or unsupported parameters.')
    if kind in TIMED: integer(params['minutes'], 1, MAX_DURATION_MINUTES, 'Duration in minutes')
    if kind == 'StartInWorkArea': integer(params['area_id'], 0, 2147483647, 'Work area ID')
    if kind == 'ConfirmError': integer(params['error_code'], 1, 2147483647, 'Expected error code')
    return params


def command_plan(kind, params, snapshot, detail=None, installation_revision=None):
    validate_command(kind, params)
    if kind in PROFILE_COMMANDS:
        return profile_command_plan(kind,params,snapshot,detail)
    if kind==maintenance_point.KIND:return maintenance_point.command_plan(snapshot,detail)
    base = '/mowers/' + identifier(snapshot['mower']['id'])
    if kind=='SetStayOutZone':
        if snapshot['capabilities'].get('stayOutZones') is not True:
            raise ValueError('This mower does not advertise stay-out-zone control.')
        if params.get('expected_installation_revision')!=installation_revision:
            raise ValueError('The installation changed. Reload the zone before changing it.')
        zone=checked_zone(detail,params['zone_id'])
        if zone['enabled']!=params['expected_enabled'] or zone['name']!=params['expected_name']:
            raise ValueError('The stay-out zone changed. Reload it; no change was sent.')
        zid=zone_id(zone['id'])
        return {'method':'PATCH','path':base+'/stayOutZones/'+zid,
                'body':{'data':{'type':'stayOutZone','id':zid,'attributes':{'enable':params['enabled']}}}}
    if kind == SCHEDULE_EXCEPTION:
        observed = stamp(snapshot.get('observed_at'))
        reported = snapshot.get('source_timestamp')
        if (snapshot.get('connected') is not True or type(reported) is not int or reported <= 0
            or not -PARK_CLOCK_SKEW_MS <= int(observed.timestamp()*1000)-reported <= PARK_OBSERVATION_SECONDS*1000):
            raise ValueError('A fresh connected mower report is needed before applying the exception.')
        planner_state = exception_planner_state(snapshot)
        if planner_state=='manual_hold':
            raise ValueError('The mower reports a manual parking hold.')
        if planner_state=='timed_hold':
            raise ValueError('The mower reports an active parking override.')
        if planner_state!='schedule':
            raise ValueError('The mower must report its normal schedule planner before applying an exception.')
        minutes = math.ceil((stamp(params['end_at'])-observed).total_seconds()/60)
        integer(minutes,1,MAX_DURATION_MINUTES,'Minutes until the selected time')
        timed = params['resume_policy']=='timed'
        data = {'type':'Park','attributes':{'duration':minutes}} if timed else {'type':'ParkUntilFurtherNotice'}
        return {'method':'POST','path':base+'/actions','body':{'data':data},
                **({'parking_minutes':minutes} if timed else {})}
    if kind=='ResetBladeCounter':
        current=blade_seconds(snapshot['statistics'].get('cuttingBladeUsageTime'))
        if current is None or current!=params['expected_seconds']:
            raise ValueError('The blade counter changed or is unavailable. Refresh before resetting it.')
        if (snapshot.get('connected') is not True or snapshot['status'].get('state') not in ('PAUSED','STOPPED','RESTRICTED')
            or snapshot['status'].get('activity') not in ('PARKED_IN_CS','CHARGING','STOPPED_IN_GARDEN')):
            raise ValueError('Pause or park the mower and refresh its status before resetting the counter.')
        return {'method':'POST','path':base+'/statistics/resetCuttingBladeUsageTime','body':None}
    if kind in ('SetArea','StartInWorkArea') and params.get('expected_installation_revision')!=installation_revision:
        raise ValueError('The installation changed. Reload the work area before sending a command.')
    if kind in ('SetArea','SetCalendar'):
        area=params['area_id']
        if snapshot['capabilities'].get('workAreas') is True:
            if area not in {a.get('workAreaId') for a in snapshot['work_areas']}: raise ValueError('Select an existing work area.')
        elif area is not None: raise ValueError('This mower does not advertise work-area support.')
        if not isinstance(detail,dict): raise ValueError('Reload the current settings before saving.')
        if kind=='SetCalendar':
            if scoped_fingerprint(detail,installation_revision)!=params['expected_fingerprint']:
                raise ValueError('The schedule or installation changed. Reload it before saving.')
            suffix=f'/workAreas/{area}/calendar' if area is not None else '/calendar'
            return {'method':'POST','path':base+suffix,'body':{'data':{'type':'calendar','attributes':{'tasks':normalize_tasks(params['tasks'],area)}}}}
        if detail.get('workAreaId') != area: raise ValueError('Wrong work-area detail returned.')
        for field,value in params['expected'].items():
            read_field='enabled' if field=='enable' else field
            if read_field not in detail or value is None or type(detail[read_field]) is not type(value) or detail[read_field] != value:
                raise ValueError('These area settings changed or are unavailable. Reload before saving; no change was sent.')
            if field in ('orientation','orientationShift') and detail.get('type')!='SYSTEMATIC':
                raise ValueError('Pattern direction requires an existing systematic work area.')
        return {'method':'PATCH','path':base+f'/workAreas/{area}',
                'body':{'data':{'type':'workArea','id':area,'attributes':params['changes']}}}
    if kind in ('SetHeadlight','SetGlobalHeight'):
        if kind=='SetHeadlight':
            if (snapshot['capabilities'].get('headlights') is not True or
                (snapshot['settings'].get('headlight') or {}).get('mode')!=params['expected_mode']):
                raise ValueError('Headlight support or its current mode changed. Refresh before saving.')
            attrs={'headlight':{'mode':params['mode']}}
        else:
            if snapshot['capabilities'].get('workAreas') is True: raise ValueError('Use per-area height for this mower.')
            if snapshot['settings'].get('cuttingHeight')!=params['expected_height']: raise ValueError('Refresh the current height before saving.')
            attrs={'cuttingHeight':params['height']}
        return {'method':'POST','path':base+'/settings','body':{'data':{'type':'settings','attributes':attrs}}}
    if kind == 'ConfirmError':
        if (snapshot['capabilities'].get('canConfirmError') is not True
            or snapshot['status'].get('error_confirmable') is not True
            or snapshot['status'].get('error_code') != params['error_code']):
            raise ValueError('The mower does not currently report a confirmable error.')
        return {'method':'POST', 'path':base+'/errors/confirm', 'body':None}
    data = {'type':kind}
    if kind in TIMED: data['attributes'] = {'duration':params['minutes']}
    if kind == 'StartInWorkArea':
        if (snapshot['capabilities'].get('workAreas') is not True or
            params['area_id'] not in {a.get('workAreaId') for a in snapshot['work_areas']}):
            raise ValueError('Select an existing work area advertised by this mower.')
        data['attributes']['workAreaId'] = params['area_id']
    return {'method':'POST', 'path':base+'/actions', 'body':{'data':data}}


def park_phase(snapshot, before, last):
    connected = snapshot.get('connected')
    if connected is False:
        return 'offline'
    old, new = before.get('source_timestamp'), snapshot.get('source_timestamp')
    if connected is not True or not all(type(t) is int and t > 0 for t in (old, new)):
        return 'unknown'
    try:
        preflight = stamp(before.get('observed_at'))
        received = stamp(snapshot.get('observed_at'))
    except ValueError:
        return 'unknown'
    age = int(received.timestamp() * 1000) - new
    if (received < preflight or new <= old or new <= int(preflight.timestamp() * 1000)
        or not -PARK_CLOCK_SKEW_MS <= age <= PARK_OBSERVATION_SECONDS * 1000
        or (last and new <= last['source_timestamp'])):
        return 'stale'

    status = snapshot['status']
    state, activity, error = status.get('state'), status.get('activity'), status.get('error_code')
    if state in ('ERROR','FATAL_ERROR') or (type(error) is int and error > 0):
        return 'fault'
    if activity == 'CHARGING':
        return 'charging'
    if activity == 'PARKED_IN_CS':
        return 'docked'
    if state in ('STOPPED','PAUSED') or activity == 'STOPPED_IN_GARDEN':
        return 'stopped'
    if activity == 'GOING_HOME':
        return 'travelling'
    if (snapshot.get('planner',{}).get('override') or {}).get('action') == 'FORCE_PARK':
        return 'park_requested'
    return 'awaiting'


def exception_planner_state(snapshot):
    planner = snapshot.get('planner') or {}
    mode = snapshot['status'].get('mode')
    if not isinstance(planner,dict): return 'other'
    override = planner.get('override')
    action = override.get('action') if isinstance(override,dict) else None
    restriction = planner.get('restrictedReason')
    if mode == 'HOME':
        return 'manual_hold'
    if mode == 'MAIN_AREA' and restriction not in ('EXTERNAL','FOTA'):
        if action == 'FORCE_PARK' or restriction == 'PARK_OVERRIDE':
            return 'timed_hold'
        if action == 'NOT_ACTIVE' and restriction in NORMAL_RESTRICTIONS:
            return 'schedule'
    return 'other'


def schedule_exception_view(operation, snapshot, now):
    request = {key:value for key,value in operation.items() if key != 'before'}
    estimated = None
    if operation['status']=='accepted' and 'parking_minutes' in operation:
        estimated = stamp(operation['submitted_at'])+timedelta(minutes=operation['parking_minutes'])
    phase = park_phase(snapshot,operation.get('before') or {},None)
    if phase == 'offline':
        report = 'offline'
    elif phase in ('stale','unknown') or not 0 <= (now-stamp(snapshot['observed_at'])).total_seconds() <= PARK_OBSERVATION_SECONDS:
        report = 'awaiting'
    else:
        report = exception_planner_state(snapshot)
    return {'request':request,'report':report,
            'reported_at':snapshot['observed_at'] if report not in ('offline','awaiting') else None,
            'estimated_end_at':estimated.isoformat() if estimated else None,
            'end_passed':now >= (estimated or stamp(operation['params']['end_at']))}


def verification(kind, params, snapshot, before, previous=None):
    """Cloud observation comparison, never a claim of physical execution."""
    if kind==maintenance_point.KIND:return maintenance_point.verification(snapshot,before,previous)
    s = snapshot['status']
    old, new = before.get('source_timestamp'), snapshot.get('source_timestamp')
    newer=type(old) is int and type(new) is int and new>old
    park = None
    if kind in PARK_ACTIONS:
        last = ((previous or {}).get('park') or {}).get('last_evidence')
        phase = park_phase(snapshot, before, last)
        newer = phase not in ('stale','offline','unknown')
        if newer:
            last = {'phase':phase, 'observed_at':snapshot['observed_at'], 'source_timestamp':new}
        park = {'phase':phase, 'last_evidence':last}
        matches = True if phase in PARK_DOCK_PHASES else False if phase in ('stopped','fault') else None
    elif kind == 'Pause': matches = s.get('state') == 'PAUSED'
    elif kind == 'ConfirmError': matches = s.get('error_code') == 0
    elif kind in ('Start','StartInWorkArea'):
        matches = s.get('state') == 'IN_OPERATION' and s.get('activity') in ('MOWING','LEAVING')
        if kind == 'StartInWorkArea': matches = matches and s.get('work_area_id') == params['area_id']
    elif kind == 'ResumeSchedule': matches = (snapshot.get('planner',{}).get('override') or {}).get('action') == 'NOT_ACTIVE'
    elif kind=='SetHeadlight': matches=(snapshot['settings'].get('headlight') or {}).get('mode')==params['mode']
    elif kind=='SetGlobalHeight': matches=snapshot['settings'].get('cuttingHeight')==params['height']
    elif kind=='SetArea':
        area=next((a for a in snapshot['work_areas'] if a.get('workAreaId')==params['area_id']),{})
        matches=all(area.get('enabled' if k=='enable' else k)==v for k,v in params['changes'].items())
    elif kind=='SetCalendar':
        tasks=snapshot.get('calendar',{}); tasks=tasks.get('tasks') if isinstance(tasks,dict) else tasks
        if isinstance(tasks,list):
            if params['area_id'] is not None: tasks=[t for t in tasks if t.get('workAreaId')==params['area_id']]
            try: matches=normalize_tasks(tasks,params['area_id'])==normalize_tasks(params['tasks'],params['area_id'])
            except ValueError: matches=None
        else: matches=None
    else: matches = None
    counter=blade_seconds(snapshot['statistics'].get('cuttingBladeUsageTime')) if kind=='ResetBladeCounter' else None
    if kind=='ResetBladeCounter':matches=counter==0 if newer and counter is not None else None
    return {'observed_at':snapshot['observed_at'], 'source_timestamp':new, 'status':s,
            'matches':matches, 'newer_source_status':newer,
            **({'park':park} if park else {}),
            **({'blade_usage_seconds':counter} if kind=='ResetBladeCounter' else {}),
            'note':'This is the latest cloud report. API acceptance and matching status do not prove physical execution.'}
