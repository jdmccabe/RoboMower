"""Public fault 161 or stationary snapshots. No login, acknowledgement or control."""
import argparse
import asyncio
from datetime import datetime, timezone
import json
import sqlite3
from uuid import uuid4

from capture_wheel_sync import PRIVATE, NativeLocationBridge, local, native
from capture_map_locations import require

# Each name must match its fixed selector in the checked Main 112.3 model.
GETTERS = """MowerApp.GetError
ChargingStation.GetCsConnected
PatternActivityPlanning.GetLastResult
LoopSystem.GetInstalledLoops
Epos.GetEnabled
Epos.GetAugmentByWireEnabled
Epos.GetDockByWireEnabled
ChargingStation.GetMowerInCS
ChargingStation.GetEcoModeEnabled
LoopSystem.GetSignalQuality
LoopSystem.GetLoopSignals
MowerApp.GetState
MowerApp.GetActivity
MowerApp.GetMode
MowerApp.GetInactiveReason
MowerApp.IsErrorConfirmable
Driver.GetSpeed
Driver.GetDriverOwner
ChargingStation.GetInstallationState
ChargingStation.GetInstallationResult
LocalPosition.IsReady
LocalPosition.IsReliable
LocalPosition.GetCoordinate
Gnss.GetNumSatUsed
GnssRtk.GetRtkSolution
GnssRtk.GetNumSatUsed
ReferenceStation.GetAvailable
ReferenceStation.GetSignalQuality
ReferenceStation.GetSignalRssi
EposService.GetConnectionStatus
EposService.GetServiceStatus
Epos.GetAvailable
EposService.GetEnabled
EposService.GetState
ReferenceStation.GetCorrectionDataChannel
ReferenceStation.GetSignalPsr
Gnss.GetGpsFix
Gnss.GetStatus
Gnss.IsReady
SearchChargingStation.GetDirectSearchChargingStationRange
SafetySupervisor.GetSafeGates
SafetySupervisor.GetWheelGateStatus
SafetySupervisor.GetBladeGateStatus
SafetySupervisor.GetWheelTwoSeparateActionsStatus
SafetySupervisor.GetBladeTwoSeparateActionsStatus
StopButton.IsActivated
StopButton.IsDeactivationBlocked
Collision.GetSensorStatus""".split()
OPS = [(4586,6),(4692,18),(5596,3),(4462,29),(6170,2),(6170,8),(6170,11),(4692,27),
       (4692,6),(4462,14),(4462,13),(4586,2),(4586,3),(4586,1),(4586,19),(4586,8),
       (5000,26),(5000,25),(4692,23),(4692,24),(5242,8),(5242,9),(5242,5),(4950,8),
       (5336,3),(5336,9),(5650,15),(5650,4),(5650,11),(6778,19),(6778,7),
       (6170,1),(6778,4),(6778,6),(5650,17),(5650,12),(4950,1),(4950,3),(4950,10),(4708,5),
       (4466,10),(4466,12),(4466,13),(4466,15),(4466,16),(4464,5),(4464,9),(4166,8)]
PUBLIC = 'IAUTHENTICAITON_LEVEL_NONE'


CORRECTIONS = ('CorrectionDataManager.IsReceivingData','CorrectionDataManager.IsDataUsed',
               'CorrectionDataManager.IsDataStreamStable')
PVT = 'Gnss.GetPvtData'
STOP = 'StopButton.IsActivated'
STILL = ('MowerApp.GetState','MowerApp.GetError','Driver.GetSpeed','blade_rpm')
STATIONARY = (*STILL, STOP, 'SafetySupervisor.GetSafeGates','SafetySupervisor.GetWheelGateStatus',
              'SafetySupervisor.GetBladeGateStatus','SafetySupervisor.GetWheelTwoSeparateActionsStatus',
              'SafetySupervisor.GetBladeTwoSeparateActionsStatus','LocalPosition.IsReady',
              'LocalPosition.IsReliable','Epos.GetAvailable','GnssRtk.GetRtkSolution',
              'ReferenceStation.GetAvailable','ReferenceStation.GetCorrectionDataChannel',
              'EposService.GetConnectionStatus',*CORRECTIONS,PVT)


def schema(stationary=False):
    native.audit_metadata()
    body=json.loads(native.MODEL.read_bytes())['body']
    types={r['name']:r for r in body['types']}
    def spec(p):
        name=p['type']
        seen=set()
        units=''
        enums={}
        while name in types:
            require(name not in seen,'Cyclic scalar')
            seen.add(name)
            t=types[name]
            units=units or t.get('postfix','')
            if t.get('enums'):
                enums={int(e['value'],0):e['key'] for e in t['enums']}
            name=t['type']
        size={'bool':1,'uint8':1,'sint8':1,'uint16':2,'sint16':2,'uint32':4,'sint32':4}[name]
        return [p['name'],name,size,units,enums]

    rows=[]
    fixed=list(zip(GETTERS,OPS,strict=True))
    if stationary:
        fixed.extend(zip((*CORRECTIONS,PVT),((6358,11),(6358,17),(6358,25),(4950,16)),strict=True))
    for name,op in fixed:
        m,=[m for m in body['methods'] if m['family']+'.'+m['command']==name]
        msg={p['key']:p['value'] for p in m['protocol']}
        require((int(msg['msgType']),int(msg['subCmd']))==op and PUBLIC in m['loginLevels'],
                'Public diagnostic definition differs')
        ins=[spec(p) for p in m.get('inParams',[])]
        sensor=op in ((4462,14),(4462,13))
        require(not ins if not sensor else len(ins)==1 and ins[0][:3]==['index','uint8',1]
                and set(ins[0][4])==set(range(5)),'Unexpected inputs')
        for i in range(5 if sensor else 1):
            arg=bytes([i]).hex() if sensor else ''
            rows.append(dict(key=name+(':'+ins[0][4][i] if sensor else ''),name=name,operation=list(op),
                             arguments_hex=arg,inputs=ins,outputs=[spec(p) for p in m['outParams']]))
    rows.extend(row for row in native.definitions()['sample'] if row['key'] in
                ('sensor_ok','wheel_left_speed','wheel_right_speed','blade_rpm'))
    if stationary:
        by_key={r['key']:r for r in rows}
        return [by_key[k] for k in STATIONARY]
    return rows


def target(stationary=False):
    with sqlite3.connect((PRIVATE/'onboard/received.sqlite3').as_uri()+'?mode=ro',uri=True) as db:
        (mid,serial),=db.execute('SELECT mower_id,serial FROM collector_devices')
    w=local('refresh')
    s=w['snapshot']
    t=local('native-telemetry')
    cfg=NativeLocationBridge().configuration(s)
    st=s['status']
    if stationary:
        from server.collector_store import CollectorStore
        from server.stop_trace import fresh_tail
        tail=fresh_tail(CollectorStore(PRIVATE/'onboard/received.sqlite3',readonly=True),
                        mid,serial,datetime.now(timezone.utc))
        # Only the anchored logger and immediate native reads provide timing.
        # An older cloud observation can veto a conflict but never prove rest.
        require(tail and (tail['state'],tail['error'],tail['activity']) in ((2,0,0),(8,161,0))
                and (st['state'],st['error_code'])==({2:'STOPPED',8:'ERROR'}[tail['state']],tail['error']),
                'Fresh stationary logger and non-conflicting cloud report required')
    else:
        require(st['state']=='ERROR' and st['error_code']==161 and st['activity']=='NOT_APPLICABLE',
                'Fault state changed')
    require(w['mode']=='live' and not w.get('status_refresh_failed') and s['connected'] is True
            and s['source']=='cloud' and t['configured'] and not t['busy']
            and t['mower_id']==mid==s['mower']['id'] and cfg and cfg[0]==serial,
            'Selected mower, fault state or availability changed')
    return (*cfg,tail['state'],tail['error']) if stationary else cfg


def summarize_stationary(queries):
    """Arrival clocks are separate from GNSS epochs and from local EPOS time."""
    pairs=[]
    for index in (0,1):
        rows={r['name']:r for r in queries if r['round']==index and r['result']==0}
        def value(name,field):
            return rows.get(name,{}).get('values',{}).get(field,{}).get('value')
        pvt=rows.get(PVT)
        epoch=value(PVT,'unixTime')
        tow=value(PVT,'iTow')
        age=None
        if pvt and type(epoch) is int and epoch>0 and type(tow) is int and 0<=tow<604800000:
            at=datetime.fromisoformat(pvt['observed_at'])
            if at.tzinfo is not None:
                age=round(at.timestamp()*1000)-epoch*1000
        def active(name):
            row=rows.get('SafetySupervisor.Get'+name+'GateStatus')
            return [k for k,v in row['values'].items() if v['value'] is True] if row else None
        pairs.append(dict(gnss_unix_s=epoch,gnss_itow_ms=tow,pc_minus_gnss_ms=age,
            gps_fix=value(PVT,'gpsFix'),software_stop=value(STOP,'isActivated'),
            wheel_blocks=active('Wheel'),blade_blocks=active('Blade'),
            rtk_solution=value('GnssRtk.GetRtkSolution','solution'),
            reference_available=value('ReferenceStation.GetAvailable','available'),
            corrections={f:value(k,f) for k,f in zip(CORRECTIONS,
                         ('isReceivingData','isDataUsed','isDataStreamStable'),strict=True)}))
    a,b=pairs
    # A GNSS epoch can advance even if the PC clock is behind. Do not
    # extrapolate a clock offset, or interpret either clock as EPOS time.
    advances=None
    if all(p['pc_minus_gnss_ms'] is not None for p in pairs):
        elapsed=(b['gnss_unix_s']-a['gnss_unix_s'])*1000
        delta=b['gnss_itow_ms']-a['gnss_itow_ms']
        received=elapsed+b['pc_minus_gnss_ms']-a['pc_minus_gnss_ms']
        advances=0<elapsed<=10000 and 0<delta<=10000 and abs(delta-elapsed)<1000 and 0<received<=10000
    recent=advances is True and all(p['gps_fix']==3 and 0<=p['pc_minus_gnss_ms']<=3000 for p in pairs)
    return dict(observations=pairs,gnss_epochs_advancing=advances,recent_advancing_gnss=recent,local_fix_time=None,
                physical_stop=None,correction_age=None,clearance_verified=False)


async def stationary_reads(getter,rows,record,save):
    require(tuple(r['key'] for r in rows)==STATIONARY,'Unexpected diagnostic order')
    state,error=record['expected']
    require((state,error) in ((2,0),(8,161)),'Unsupported diagnostic state')
    expected={'MowerApp.GetState':('mowerState',state),'MowerApp.GetError':('errorCode',error),
              'Driver.GetSpeed':('speed',0),'blade_rpm':('speed',0)}
    for index in (0,1):
        if index:
            await asyncio.sleep(2)
        for row in rows+rows[:len(STILL)]:
            q=await getter(row)
            if row['key']==PVT and q['result']==0:
                q=dict(q,values={k:q['values'][k] for k in ('unixTime','iTow','gpsFix','numSatUsed')})
            record['queries'].append(dict(q,round=index))
            save()
            if row['key'] in STILL:
                field,value=expected[row['key']]
                require(q['result']==0 and q['values'][field]['value']==value,'Stationary evidence lost')
            require(q['result']==0,'Diagnostic unavailable')
    record['summary']=summarize_stationary(record['queries'])
    record['complete']=True


async def collect(getter,rows,record,save):
    repeat={'ChargingStation.GetCsConnected','GnssRtk.GetRtkSolution','GnssRtk.GetNumSatUsed',
            'Gnss.GetNumSatUsed','ReferenceStation.GetSignalQuality','LocalPosition.IsReliable',
            'LocalPosition.GetCoordinate','LoopSystem.GetSignalQuality'}
    repeated=[r for r in rows if r['name'] in repeat]
    for index in range(4):
        if index:
            await asyncio.sleep(3)
        block=rows if not index else [rows[0]]+repeated
        for row in block+[rows[0]]:
            q=await getter(row)
            record['queries'].append(dict(q,round=index))
            save()
            if row['name']=='MowerApp.GetError':
                require(q['result']==0 and next(iter(q['values'].values()))['value']==161,'Native fault changed')
            if row['name'] in repeat:
                require(q['result']==0,'Unavailable time series')
    record['complete']=True


async def read(rows,record,path,stationary=False):
    serial,address,*expected=target(stationary)
    if stationary:
        record['expected']=expected
    device=native.BLEDevice(address,'AM440 iQ',None)
    async with native.BleakClient(device,timeout=15,pair=False,winrt={'use_cached_services':False,'address_type':'public'}) as client:
        session=native.TelemetrySession(client)
        session.allowed={(tuple(r['operation']),bytes.fromhex(r['arguments_hex'])) for r in rows}
        session.allowed.update((op,b'') for op in native.IDENTITY)
        await client.start_notify(native.READ,session.receive)
        try:
            await asyncio.sleep(5)
            await session.read_status('Main',40,queries=(('node_version',96,0),('serial',4698,10)))
            ident=session.report['queries']
            require(len(ident)==2 and all(q['result']==0 for q in ident)
                    and ident[0]['text']==native.VERSION and ident[1]['value']==serial,'Wrong mower or firmware')
            record.update(identity_verified=True,version=native.VERSION)
            capture=stationary_reads if stationary else collect
            await capture(session.getter,rows,record,lambda:path.write_text(json.dumps(record)))
        finally:
            await session.close_link()
            record['closed']='close_link_response' in session.report
            await client.stop_notify(native.READ)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute',action='store_true')
    parser.add_argument('--stationary',action='store_true',help='Two read-only stopped-state gate and correction snapshots')
    args=parser.parse_args()
    rows=schema(args.stationary)
    print(len(rows),'fixed public getters', 'stationary' if args.stationary else 'error 161')
    if not args.execute:return
    folder=PRIVATE/'diagnostics'/('stationary-link' if args.stationary else 'station-161')
    folder.mkdir(parents=True,exist_ok=True)
    path=folder/('native-'+str(uuid4())+'.json')
    rec=dict(started=native.now(),queries=[],identity_verified=False,complete=False)
    try:
        asyncio.run(asyncio.wait_for(read(rows,rec,path,args.stationary),40 if args.stationary else 80))
    except Exception as exc:
        rec['failure']=type(exc).__name__
        rec['detail']=str(exc)
    finally:
        rec['finished']=native.now()
        path.write_text(json.dumps(rec,indent=2))
    print({k:v for k,v in rec.items() if k not in ('queries','detail')},len(rec['queries']))
    return int(not (rec['complete'] and rec.get('closed')))


if __name__=='__main__':
    raise SystemExit(main())
