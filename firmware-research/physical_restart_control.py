"""One ordinary reset followed promptly by a new physical BLE connection.

No firmware/staging, PIN/settings or motion. Only read-only connection attempts
can repeat; authentication, reset and the logging enable/disable pair cannot.
Old controls and the startup classifier remain unchanged.
"""
import argparse
import asyncio
from datetime import datetime, timezone
from hashlib import sha256
import json
import struct
import threading
import time

from bleak.exc import BleakError
import ordinary_restart_control as original
from ble_tls_trust_test import TrustSession

read, trace, require = original.read, original.trace, original.require
observer, login = original.observer, original.login
PRIVATE = read.ROOT/'private/physical-reconnect-startup-20261119'
PLAN, AUTH_CLAIM, RESET_CLAIM, OBS_CLAIM = (PRIVATE/n for n in
    ('plan.json','authentication-attempt.json','restart-attempt.json','observation-attempt.json'))
SOURCES = tuple(sorted(set(original.SOURCES+('physical_restart_control.py','test_physical_restart_control.py'))))
REQUIRED_PIN = None
FOLLOWUP = read.ROOT/'private/ordinary-restart-after-storage-20261119/read-only-followup-20261119T062939565523Z/result.json'
PROOFS = ('docs/verification/native-log-persistence-live-2026-11-19.json',
          'docs/verification/native-autofota-baseline-cleanup-live-2026-11-15.json',
          str(FOLLOWUP.relative_to(read.ROOT.parent)).replace('\\','/'),
          'firmware-research/private/physical-reconnect-startup-20261119/source-bound-checks.json')


class PublicSession(read.LoggingSession):
    service = TrustSession.service

    def __init__(self, client):
        super().__init__(client)
        self.allowed.add(((4664,22),b''))


def preparation():
    image = login.audit_authentication(); plan = json.loads(PLAN.read_text())
    require(set(plan['sources'])==set(SOURCES) and set(plan['proofs'])==set(PROOFS), 'Complete physical-reconnect seal required')
    for name,digest in plan['sources'].items():
        require(sha256((read.ROOT/name).read_bytes()).hexdigest()==digest, 'Source changed: '+name)
    for name,digest in plan['proofs'].items():
        require(sha256((read.ROOT.parent/name).read_bytes()).hexdigest()==digest, 'Evidence changed: '+name)
    require(not any(p.exists() for p in (AUTH_CLAIM,RESET_CLAIM,OBS_CLAIM)), 'Used physical-reconnect control claim; never replay')
    cleanup=json.loads((read.ROOT.parent/PROOFS[1]).read_text())
    require(cleanup['owned_invalidation_acknowledged'] and cleanup['current_image_sha256']==read.archive.BASE_SHA,
            'Retired owned installer and exact baseline required')
    login.matching_key(image,login.service_key(login.KEY_SOURCE))
    return image


def client():
    return read.BleakClient(read.BLEDevice(read.address(),'AM440 iQ',None),timeout=12,pair=False,
                           winrt={'use_cached_services':False,'address_type':'public'})


async def close_initial(c, auth, receiver, record):
    if record.get('restart_transmission_begun'):
        # The processor/link can be gone. Do not issue more RPCs on that link.
        record['obsolete_main_link_not_reused'] = True
    else:
        if auth is not None and auth.signature_sent:
            role=await auth.service(4664,0)
            require(role in (b'\0',b'\2'),'Unexpected cleanup role')
            if role==b'\2': await auth.service(4664,15)
            require(await auth.service(4664,0)==b'\0','Public logout required')
            record['public_logout_before_unsent_reset'] = True
        active=receiver[0]
        if 'close_link_response' not in active.report: await active.close_link()
    try: await c.stop_notify(read.READ)
    except Exception as error:
        if not record.get('restart_transmission_begun'): raise
        record['old_notification_cleanup_error_type']=type(error).__name__


async def send_once(run,record,persist,image):
    async with client() as c:
        prelude=observer.LogFiles(c);receiver=[prelude];auth=None
        await c.start_notify(read.READ,lambda sender,data:receiver[0].receive(sender,data))
        try:
            await asyncio.sleep(10)
            await prelude.read_status('Main',40,queries=observer.IDENTITY);observer.early.identity(prelude)
            await read.keep_awake(prelude);await prelude.list_files()
            record['baseline_files']=[dict(x) for x in prelude.report['files']]
            trace.save(run/'files-before.json',record['baseline_files'])
            record['baseline_log_sequence']=observer.last_log(record['baseline_files'])
            require(record['baseline_log_sequence']>=0,'Known current log directory required')
            await prelude.close_link()
            require('close_link_response' in prelude.report and not prelude.buffer,'Initial public link close/handoff unverified')
            auth=original.ControlSession(c,record,persist);receiver[0]=auth
            record['phase']='fixed_service_authentication';persist()
            await login.authenticate_fixed(auth,run,record,persist,image,login.service_key(login.KEY_SOURCE),
                claim=AUTH_CLAIM,plan_digest=sha256(PLAN.read_bytes()).hexdigest(),required_pin=REQUIRED_PIN)
            record['before_restart']=await read.status_snapshot(auth)
            require(trace.admit_quiescent(record['before_restart'],2)==record['pin_before'],'PIN/state changed before reset')
            record['mode_before_restart']=await auth.readiness_byte((4586,1))
            require(await auth.readiness_byte((5296,27))==1,'FOTA module not ready')
            record['restart_identity']=await read.identity_again(auth,read.SERIAL)
            trace.durable_claim(RESET_CLAIM,dict(run=str(run),plan_sha256=sha256(PLAN.read_bytes()).hexdigest(),
                scope='One NormalRestart; promptly release old physical BLE and observe on fresh transport. No replay.'))
            auth.restart_armed=True;record['_restart_ns']=time.monotonic_ns()
            try: await original.send_restart_once(auth,record,persist)
            except Exception as error:
                record['reset_write_error_type']=type(error).__name__;persist()
                if not record.get('restart_transmission_begun'): raise
        finally:
            await close_initial(c,auth,receiver,record);persist()
    record['old_physical_transport_closed']=True;persist()


async def observe_once(run,record,persist,image):
    async with client() as c:
        hub=observer.early.MainLinks(c);prelude=PublicSession(c);hub.register(prelude);receiver=[prelude]
        await c.start_notify(read.READ,lambda sender,data:receiver[0].receive(sender,data))
        close_errors=[]
        try:
            await asyncio.sleep(10)
            await prelude.read_status('Main',40,queries=observer.IDENTITY);observer.early.identity(prelude)
            await read.keep_awake(prelude);record['fresh_transport_before']=await read.status_snapshot(prelude)
            original.admit_after(record['fresh_transport_before'],record)
            await hub.close(prelude);observer.handoff_public_parser(hub,prelude,receiver)
            if not record.get('observation_claimed'):
                trace.durable_claim(OBS_CLAIM,dict(run=str(run),plan_sha256=sha256(PLAN.read_bytes()).hexdigest(),
                    scope='One logging-enable/disable pair and bounded public startup observation; no reset/auth replay'))
                record['observation_claimed']=True;persist()
            record['phase']='fresh_physical_startup_observation';persist()
            await observer.observe(hub,run,record,persist,image,
                admit_after=lambda snapshot:original.admit_after(snapshot,record))
            final=PublicSession(c);await observer.identified(hub,final)
            require(await final.service(4664,0)==b'\0','Public role required after restart')
            raw=await final.service(4664,22);require(len(raw)==16,'Four final counters required')
            record['attempts_after']=list(struct.unpack('<4I',raw))
            require(record['attempts_after']==record['attempts_before'],'Authentication counters changed')
            record['auth_counters_unchanged']=True;await hub.close(final)
        finally:
            for s in list(hub.sessions.values()):
                try: await asyncio.wait_for(hub.close(s),timeout=2)
                except Exception as error: close_errors.append(type(error).__name__)
            await c.stop_notify(read.READ)
            record.setdefault('physical_attempt_cleanup',[]).append(dict(
                attempt=record['fresh_physical_attempt'],link_close_errors=close_errors))
            record['last_physical_link_cleanup_verified']=not close_errors
            record['fresh_transport_logical_links']=len(hub.used);persist()


async def observe_fresh(run,record,persist,image):
    for attempt in range(3):
        record['fresh_physical_attempt']=attempt+1;persist()
        try: return await observe_once(run,record,persist,image)
        except (TimeoutError, BleakError) as error:
            record.setdefault('read_only_reconnect_errors',[]).append(dict(attempt=attempt+1,error_type=type(error).__name__));persist()
            # Never enable a second log stream after an uncertain first enable.
            if record.get('enable_claimed') or attempt==2: raise
            await asyncio.sleep(2)


async def execute(run,record,image):
    def persist(): trace.save(run/'result.json',{k:v for k,v in record.items() if not k.startswith('_')})
    try: await send_once(run,record,persist,image)
    except Exception as error:
        if not record.get('restart_transmission_begun'): raise
        record['old_transport_exit_error_type']=type(error).__name__;persist()
    require(record.get('restart_transmission_begun'),'No reset transmitted; no post-reset acceptance')
    await observe_fresh(run,record,persist,image)
    require(record.get('auth_counters_unchanged') and record.get('public_state_and_pin_unchanged')
            and record.get('last_physical_link_cleanup_verified') and not record.get('metadata_overflow'),
            'Fresh observation or cleanup incomplete')
    record['status']='NORMAL_RESTART_FRESH_PHYSICAL_BLE_IMAGE_AND_STARTUP_VERIFIED';persist()


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--execute',action='store_true');args=parser.parse_args(argv)
    if not args.execute: login.audit_authentication();print('OFFLINE_FRESH_PHYSICAL_RESTART_CONTROL_NO_HARDWARE');return 0
    image=preparation()
    with read.NativeOperationGate(threading.Lock(),read.ReadOnlyJobs(read.APP_PRIVATE/'observations.sqlite3'),read.APP_PRIVATE/'native-activity.lock'):
        observer.pico_absent()
        run=PRIVATE/('restart-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'));run.mkdir()
        record=dict(status='FRESH_PHYSICAL_RESTART_PENDING',blocks=[],after_blocks=[],firmware_actions=0,
                    pin_requests=0,settings_writes=0,motion_requests=0,plan_sha256=sha256(PLAN.read_bytes()).hexdigest())
        try: asyncio.run(asyncio.wait_for(execute(run,record,image),timeout=300));code=0
        except Exception as error:record.update(status='FRESH_PHYSICAL_RESTART_STOPPED_NO_RETRY',error_type=type(error).__name__);code=1
        trace.save(run/'result.json',{k:v for k,v in record.items() if not k.startswith('_')})
        print(json.dumps(dict(status=record['status'],run=str(run))));return code


if __name__=='__main__':raise SystemExit(main())
