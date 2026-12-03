"""One normal vendor-app maintenance action using the existing owner account.

This endpoint is traced from the vendor app,not advertised by the public AMC
schema. No app credentials, PIN, native RPC or firmware change is used here.
"""
import re
import time
from .service_imports import ApiError,identifier
from .activity import stamp

KIND='ParkAtMaintenancePoint'
BASE='https://amc-api.dss.husqvarnagroup.net'
LIST='/app/v1/mowers/'
MAX_OBSERVATION_SECONDS=900
MAX_STATUS_AGE_MS=180000


def require(ok,message):
    if not ok:raise ValueError(message)


def serial(snapshot):
    value=(snapshot.get('mower') or {}).get('serial_number')
    require(type(value) is int and value>0,'The selected mower needs a verified serial number.')
    return str(value)


def request(client,method,path):
    allowed=(method=='GET' and path==LIST or method=='POST' and
        re.fullmatch(r'/app/v1/mowers/[A-Za-z0-9_-]{1,128}/control/park/poi',path))
    require(allowed,'Only the fixed maintenance-point endpoint is allowed.')
    client.login()
    time.sleep(max(0,1-(time.monotonic()-client.last_request)))
    client.last_request=time.monotonic()
    headers={'Authorization':'Bearer '+client.token,'X-Api-Key':client.key,
        'Authorization-Provider':'husqvarna','Accept':'application/json','Content-Type':'application/json'}
    return client.send(method,BASE+path,headers,b'' if method=='POST' else None)


def read_resource(client,snapshot):
    expected=serial(snapshot)
    status,rows=request(client,'GET',LIST)
    require(status==200 and isinstance(rows,list) and len(rows)<=1000,'The maintenance backend did not return a usable mower list.')
    matching=[r for r in rows if isinstance(r,dict) and type(r.get('mowerSerialId')) is str and r['mowerSerialId']==expected]
    require(len(matching)==1,'The maintenance backend must identify exactly one mower with the selected serial.')
    return matching[0]


def command_plan(snapshot,resource):
    require(isinstance(resource,dict) and resource.get('mowerSerialId')==serial(snapshot),'The maintenance destination belongs to another mower.')
    mid=resource.get('id');require(isinstance(mid,str) and 1<=len(mid)<=128,'The maintenance backend mower ID is unavailable.')
    mid=identifier(mid)
    caps=resource.get('capabilities');state=resource.get('status')
    require(isinstance(caps,dict) and caps.get('epos') is True and caps.get('sites') is True,'This mower does not report EPOS maintenance-point support.')
    require(resource.get('valueFound') is True and isinstance(state,dict) and state.get('valueFound') is True
        and state.get('connected') is True,'The maintenance backend does not report a connected mower.')
    require(state.get('startupSequenceRequired') is False,'The mower requires its normal startup sequence before remote maintenance parking.')
    error=state.get('lastErrorCode');require(type(error) is int and error==0,'Resolve the mower error before requesting maintenance parking.')
    mode=state.get('mowerStatus') or {}
    require(isinstance(mode,dict) and mode.get('state') in ('IN_OPERATION','RESTRICTED','PAUSED','STOPPED'),
        'The mower is not ready for a maintenance-point request.')
    return {'transport':'maintenance-point','method':'POST','path':LIST+mid+'/control/park/poi','body':None}


def submit(client,plan):
    require(plan.get('transport')=='maintenance-point' and plan.get('method')=='POST' and plan.get('body') is None,
        'The fixed maintenance command changed.')
    return request(client,'POST',plan['path'])


def verification(snapshot,before,previous=None):
    old,new=before.get('source_timestamp'),snapshot.get('source_timestamp')
    last=((previous or {}).get('maintenance') or {}).get('last_evidence')
    connected=snapshot.get('connected');phase='unknown';fresh=False
    try:
        observed=stamp(snapshot.get('observed_at'));started=stamp(before.get('observed_at'))
        age=int(observed.timestamp()*1000)-new if type(new) is int else None
    except (ValueError,TypeError):observed=started=age=None
    if connected is False:phase='offline'
    elif connected is True and observed is not None and all(type(t) is int and t>0 for t in (old,new)):
        if observed<started or new<=old or new<=int(started.timestamp()*1000) or not -1000<=age<=MAX_STATUS_AGE_MS or last and new<=last['source_timestamp']:
            phase='stale'
        else:
            fresh=True;state=snapshot['status'];mode=state.get('mode');activity=state.get('activity')
            if state.get('state') in ('ERROR','FATAL_ERROR','ERROR_AT_POWER_UP') or (type(state.get('error_code')) is int and state['error_code']>0):phase='fault'
            elif state.get('state') in ('STOPPED','PAUSED'):phase='manual_action'
            elif activity in ('CHARGING','PARKED_IN_CS'):phase='at_charger'
            elif mode=='POI' and state.get('inactive_reason')=='SEARCHING_FOR_SATELLITES':phase='satellite_search'
            elif mode=='POI' and activity in ('GOING_HOME','LEAVING'):phase='travelling'
            elif mode=='POI' and activity=='STOPPED_IN_GARDEN' and state.get('state') in ('RESTRICTED','IN_OPERATION'):phase='parked_reported'
            elif mode=='POI':phase='requested'
            else:phase='awaiting'
    if fresh:last={'phase':phase,'observed_at':snapshot['observed_at'],'source_timestamp':new}
    matches=True if phase=='parked_reported' else False if phase in ('fault','manual_action') else None
    return {'observed_at':snapshot.get('observed_at'),'source_timestamp':new,'status':snapshot['status'],
        'matches':matches,'newer_source_status':fresh,'maintenance':{'phase':phase,'last_evidence':last},
        'note':'Maintenance mode and a stopped-in-garden report do not independently verify the physical destination.'}
