"""One local, read-only sensor study after an already requested maintenance trip.

Run from app with python -m server.parked_wheel_study. No movement API, login,
credential storage or installation. Closing the app ends this observer.
"""
from datetime import datetime,timezone
from http.client import HTTPConnection
import json
from pathlib import Path
import sqlite3
import time

ROOT=Path(__file__).resolve().parents[1]/'private'
WINDOW=12*3600
STATUS=ROOT/'runtime'/'parked-wheel-study.json'


def timestamp(value):
    at=datetime.fromisoformat(value)
    if at.tzinfo is None:raise ValueError('Expected a time zone')
    return at.timestamp()


def evaluate(workspace,mid,request_id,now):
    snap=workspace['snapshot']
    commands=workspace['commands']
    if (workspace['mode']!='live' or snap['source']!='cloud' or snap['mower']['id']!=mid
        or not commands or commands[0]['id']!=request_id or commands[0]['kind']!='ParkAtMaintenancePoint'
        or commands[0]['status']!='accepted'):
        return 'target_changed'
    started=timestamp(commands[0]['created_at'])
    if not 0<=now-started<WINDOW:return 'expired'
    status=snap['status']
    source=snap.get('source_timestamp')
    if (snap['connected'] is not True or workspace.get('status_refresh_failed')
        or type(source) is not int or not started<source/1000<=now+1 or now-source/1000>180
        or not 0<=now-timestamp(snap['observed_at'])<=120):
        return 'waiting_for_fresh_status'
    if status.get('error_code')!=0:return 'waiting_for_fault_to_clear'
    if status.get('mode')!='POI':return 'maintenance_mode_ended'
    if status.get('activity')!='STOPPED_IN_GARDEN' or status.get('state') not in ('IN_OPERATION','RESTRICTED'):
        return 'waiting_for_parked_report'
    return 'ready'


def local(path,body=None):
    if path not in ('workspace','native-telemetry','native-telemetry/wheel-study'):
        raise ValueError('Unexpected endpoint')
    if (body is not None)!=(path=='native-telemetry/wheel-study'):raise ValueError('Invalid read')
    connection=HTTPConnection('127.0.0.1',8321,timeout=85 if body else 15)
    try:
        connection.request('POST' if body else 'GET','/api/'+path,
                           json.dumps(body) if body else None,{'Content-Type':'application/json'})
        response=connection.getresponse()
        if response.status!=200:raise ValueError('Local read unavailable')
        return json.loads(response.read())
    finally:connection.close()


def once(mid,request_id,save,read=local,clock=time.time,sleep=time.sleep):
    last=None
    while True:
        workspace=read('workspace')
        state=evaluate(workspace,mid,request_id,clock())
        if state=='ready':
            telemetry=read('native-telemetry')
            if telemetry.get('mower_id')!=mid or not telemetry.get('map_sha256') or not telemetry.get('configured'):
                return save('configuration_changed')
            if not telemetry.get('busy'):
                if evaluate(read('workspace'),mid,request_id,clock())!='ready':return save('state_changed')
                save('capture_requested_once')
                response=read('native-telemetry/wheel-study',dict(expected_mower_id=mid,
                                                                  expected_map_sha256=telemetry['map_sha256']))
                capture=response.get('latest_capture') or {}
                summary=capture.get('wheel_study')
                if (not summary or response.get('mower_id')!=mid
                    or capture.get('capture_id')==(telemetry.get('latest_capture') or {}).get('capture_id')):
                    return save('capture_unconfirmed')
                return save('partial' if capture['status']=='partial' else 'captured',summary)
            state='waiting_for_reader'
        if state!=last:
            save(state)
            last=state
        if not state.startswith('waiting_'):return
        sleep(45)


def main():
    from .native_lease import NativeFileMutex
    with NativeFileMutex(STATUS.with_suffix('.lock')):
        with sqlite3.connect((ROOT/'onboard'/'received.sqlite3').as_uri()+'?mode=ro',uri=True) as db:
            (mid,),=db.execute('SELECT mower_id FROM collector_devices').fetchall()
        command=local('workspace')['commands'][0]
        request_id=command['id']
        claimed=False
        if STATUS.exists():
            previous=json.loads(STATUS.read_text())
            if previous['request_id']==request_id and previous['claimed']:return
        def save(state,summary=None):
            nonlocal claimed
            claimed=claimed or state=='capture_requested_once'
            tmp=STATUS.with_suffix('.tmp')
            tmp.write_text(json.dumps(dict(request_id=request_id,claimed=claimed,state=state,summary=summary,
                                           at=datetime.now(timezone.utc).isoformat())))
            tmp.replace(STATUS)
        try:once(mid,request_id,save)
        except Exception:
            save('capture_unconfirmed' if claimed else 'app_unavailable')
            raise


if __name__=='__main__':main()
