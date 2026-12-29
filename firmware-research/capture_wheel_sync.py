"""One read-only timing study on the registered mower. No settings or control."""
import argparse
import asyncio
import json
import sqlite3
import time
from datetime import datetime
from http.client import HTTPConnection
from uuid import uuid4
from bleak import BleakScanner

import capture_native_telemetry as native
from server.map_locations import NativeLocationBridge
from server.wheel_sync import ORDER, compare_turns, summarize

PRIVATE = native.ROOT.parent/'app/private'
CHECKS = ('blade_rpm','sensor_ok','imu_ready','imu_reliable','odometry_ready')
COUNT = 48


def local(name):
    if name not in ('refresh','native-telemetry'):
        raise ValueError('Unexpected read')
    conn=HTTPConnection('127.0.0.1',8321,timeout=35)
    try:
        refresh=name=='refresh'
        conn.request('POST' if refresh else 'GET','/api/'+name,
                     '{}' if refresh else None,{'Content-Type':'application/json'})
        reply=conn.getresponse()
        native.require(reply.status==200,'Local app unavailable')
        return json.loads(reply.read())
    finally:
        conn.close()


def approach_matches(workspace,request_id):
    commands=workspace['commands']
    if not request_id or not commands:return False
    c=commands[0]
    s=workspace['snapshot']
    st=s['status']
    started=datetime.fromisoformat(c['created_at'])
    return (c['id']==request_id and c['kind']=='ParkAtMaintenancePoint' and c['status']=='accepted'
            and started.tzinfo is not None and started.timestamp()*1000<s['source_timestamp']
            and 0<=time.time()-started.timestamp()<=900 and st['mode']=='POI'
            and st['state']=='IN_OPERATION' and st['activity'] in ('LEAVING','GOING_HOME')
            and st.get('inactive_reason')=='NONE')


def target(observe_return=False,approach_id=None):
    with sqlite3.connect((PRIVATE/'onboard/received.sqlite3').as_uri()+'?mode=ro',uri=True) as db:
        (mid,serial),=db.execute('SELECT mower_id,serial FROM collector_devices')
    w=local('refresh')
    t=local('native-telemetry')
    s=w['snapshot']
    st=s['status']
    config=NativeLocationBridge().configuration(s)
    parked=(st['mode'],st['activity']) in (('HOME','PARKED_IN_CS'),('POI','STOPPED_IN_GARDEN'))
    returning=(st['mode']=='HOME' and st['activity']=='GOING_HOME' and st['state']=='IN_OPERATION')
    activity_ok=approach_matches(w,approach_id) if approach_id else (returning if observe_return else parked)
    native.require(w['mode']=='live' and not w.get('status_refresh_failed') and s['connected'] is True
                   and s['source']=='cloud' and t['configured'] and not t['busy']
                   and t['mower_id']==mid==s['mower']['id'] and config and config[0]==serial
                   and -1<=time.time()-s['source_timestamp']/1000<=180
                   and st['error_code']==0 and activity_ok
                   and st['state'] in ('IN_OPERATION','RESTRICTED'),
                   'Fresh matching activity on the configured mower required')
    return config


async def collect(getter, record):
    specs={r['key']:r for r in native.definitions()['sample']}
    start=time.monotonic_ns()
    async def read(key):
        query=await getter(specs[key])
        native.require(query['result']==0,'Unavailable sensor')
        query['receipt_ms']=(time.monotonic_ns()-start)//1_000_000
        return query

    async def checks(label):
        record[label]=q={k:await read(k) for k in CHECKS}
        native.require(q['blade_rpm']['values']['speed']['value']==0 and
                       q['sensor_ok']['values']['isOk']['value'] is True and
                       all(q[k]['values']['isReady']['value'] is True for k in ('imu_ready','odometry_ready')),
                       'Sensors not ready or blade active')
        return q['imu_reliable']['values']['isReliable']['value']

    approach=bool(record.get('approach_id'))
    moving=record.get('observe_return') is True or approach
    flag=await checks('before')
    record['order']=list(ORDER)
    deadline=time.monotonic()+(60 if approach else 30)
    for i in range(360 if approach else 180 if moving else COUNT):
        if time.monotonic()>=deadline:break
        # Periodic reference checks interrupt the fast stream. Never
        # integrate across a reference block even if the replies were fast.
        if moving and i%30==0:
            ref={k:await read(k) for k in ('blade_rpm','ready_before','reliable_before','pose_before')}
            record.setdefault('references',[]).append(dict(index=i,queries=ref))
            native.require(ref['blade_rpm']['values']['speed']['value']==0,'Blade active')
        began=time.monotonic_ns()
        q={k:await read(k) for k in ORDER}
        record['queries'].append(q)
        imu=q['imu_orientation']['values']
        frame=dict(index=i,session=record['id']+('-'+str(i//30) if moving else ''),
                   reference_ms=q['imu_orientation']['receipt_ms'],
                   left_receipt_ms=q['wheel_left_speed']['receipt_ms'],
                   right_receipt_ms=q['wheel_right_speed']['receipt_ms'],
                   pose_receipt_ms=q['odometry_pose']['receipt_ms'],
                   imu_ms=imu['time']['value'],yaw_tenths=imu['yaw']['value'],
                   pose_ticks=q['odometry_pose']['values']['time']['value'],
                   left=q['wheel_left_speed']['values']['speed']['value'],
                   right=q['wheel_right_speed']['values']['speed']['value'],
                   ready=True,complete=True,imu_reliability_raw=flag)
        record['frames'].append(frame)
        if not moving:
            native.require(frame['left']==frame['right']==0,'Motion detected during stationary test')
        await asyncio.sleep(max(0,.1-(time.monotonic_ns()-began)/1e9))
    native.require(len(record['frames'])>=2 and (moving or len(record['frames'])==COUNT),'Incomplete capture')
    native.require(await checks('after')==flag,'Sensor reliability changed')
    record['timing']=summarize(record['frames'])
    if moving:record['comparison']=compare_turns(record['frames'])


async def wait_nearby(address,record,*,clock=time.monotonic,timeout=135):
    ready=asyncio.Event()
    seen=[]
    def heard(device,report):
        if device.address.casefold()!=address.casefold():return
        now=clock()
        seen[:]=[t for t in seen if now-t<=5]
        if -78<=report.rssi<0:seen.append(now)
        if len(seen)>=3:
            record['nearby_rssi']=report.rssi
            ready.set()
    async with BleakScanner(detection_callback=heard):
        await asyncio.wait_for(ready.wait(),timeout)


async def capture(serial,address,record):
    device=native.BLEDevice(address,'AM440 iQ',None)
    if record.get('approach_id'):
        await wait_nearby(address,record)
        native.require(target(approach_id=record['approach_id'])==(serial,address),
                       'Maintenance trip or target changed during discovery')
    async with native.BleakClient(device,timeout=12,pair=False,winrt={'use_cached_services':False,'address_type':'public'}) as client:
        session=native.TelemetrySession(client)
        await client.start_notify(native.READ,session.receive)
        try:
            await asyncio.sleep(5)
            await session.read_status('Main',40,queries=(('node_version',96,0),('serial',4698,10)))
            q=session.report['queries']
            native.require(len(q)==2 and all(r['result']==0 for r in q)
                           and q[0]['text']==native.VERSION and q[1]['value']==serial,'Wrong target')
            record['identity_verified']=True
            await collect(session.getter,record)
        finally:
            await session.close_link()
            record['closed']='close_link_response' in session.report
            await client.stop_notify(native.READ)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--execute',action='store_true')
    mode=p.add_mutually_exclusive_group()
    mode.add_argument('--observe-return',action='store_true',help='Passively observe an existing, supervised trip home')
    mode.add_argument('--observe-approach',metavar='REQUEST_ID',help='Observe one existing trip to the maintenance point')
    args=p.parse_args()
    native.audit_metadata()
    specs={r['key'] for r in native.definitions()['sample']}
    native.require(set(ORDER+CHECKS)<=specs,'Fixed sensor list changed')
    if not args.execute:
        print('Offline getter audit passed. No hardware contacted.')
        return 0
    record=dict(id=str(uuid4()),started=native.now(),queries=[],frames=[],identity_verified=False,
                observe_return=args.observe_return,approach_id=args.observe_approach)
    folder=PRIVATE/'telemetry'
    folder.mkdir(exist_ok=True)
    path=folder/('wheel-sync-'+record['id']+'.json')
    try:
        serial,address=target(args.observe_return,args.observe_approach)
        record['serial']=serial
        asyncio.run(asyncio.wait_for(capture(serial,address,record),270 if args.observe_approach else 60))
        native.require(record['closed'],'Link close unconfirmed')
        record['status']='captured'
    except Exception as e:
        record.update(status='stopped',error=type(e).__name__,detail=str(e))
    record['finished']=native.now()
    with path.open('x',encoding='utf-8') as f:
        json.dump(record,f)
    print(json.dumps(dict(status=record['status'],identity=record['identity_verified'],error=record.get('error'),
                          frames=len(record['frames']),timing={k:v for k,v in record.get('timing',{}).items() if k!='segments'})))
    return int(record['status']!='captured')


if __name__=='__main__':
    raise SystemExit(main())
