"""Read-only follow-up to the interrupted PIN-off restart recording.

No reset, authentication, log control, setting, firmware or motion command.
The failed original remains unchanged; this capture has its own stable minute.
"""
import argparse
import asyncio
from datetime import datetime, timezone
from hashlib import sha256
import json
import struct
import threading
import traceback

import physical_restart_control as control
from record_json import save

read, trace, observer, require = control.read, control.trace, control.observer, control.require
PRIVATE=read.ROOT/'private/pin-off-persistence-20261119'
PARENT=PRIVATE/'restart-20261119T131833804777Z'
PLAN=PRIVATE/'followup-plan.json'
CLAIM=PRIVATE/'read-only-followup-attempt.json'
SOURCES=tuple(sorted(set(control.SOURCES+('inspect_pin_off_restart.py','record_json.py','test_record_json.py'))))


def preparation():
    plan=json.loads(PLAN.read_text())
    require(set(plan['sources'])==set(SOURCES),'Complete read-only follow-up source seal required')
    for name,digest in plan['sources'].items():
        require(sha256((read.ROOT/name).read_bytes()).hexdigest()==digest,'Changed follow-up source: '+name)
    raw=(PARENT/'result.json').read_bytes();original=json.loads(raw)
    require(sha256(raw).hexdigest()==plan['parent_result_sha256'],'Original failure changed')
    require(original['status']=='FRESH_PHYSICAL_RESTART_STOPPED_NO_RETRY'
            and original['error_type']=='PermissionError' and original['pin_before'] is False
            and original['restart_frame_transmitted'] and original['disable_acknowledged']
            and original['last_physical_link_cleanup_verified'],'Closed interrupted recording required')
    image=control.login.audit_authentication();read.verifier.check_blocks(original['blocks'],image)
    require(not CLAIM.exists(),'Follow-up already attempted; never replay')
    return image,original


async def capture(run,record,image):
    def persist():save(run/'result.json',record)
    async with control.client() as client:
        hub=observer.early.MainLinks(client);initial=control.PublicSession(client)
        hub.register(initial);receiver=[initial]
        await client.start_notify(read.READ,lambda sender,data:receiver[0].receive(sender,data))
        try:
            await asyncio.sleep(5)
            await initial.read_status('Main',40,queries=observer.IDENTITY);observer.early.identity(initial)
            await read.keep_awake(initial);record['before']=await read.status_snapshot(initial)
            require(trace.admit_quiescent(record['before'],0) is False,'PIN-off quiescent public Main required')
            await hub.close(initial);observer.handoff_public_parser(hub,initial,receiver)
            session=control.PublicSession(client);await observer.identified(hub,session)
            record['stable_version_checks']=0
            for i in range(12):
                await observer.version_only(session);record['stable_version_checks']+=1
                if i%3==0:await read.keep_awake(session)
                persist();await asyncio.sleep(5)
            await hub.close(session)
            session=control.PublicSession(client);await observer.identified(hub,session)
            await observer.fingerprints(session,record['after_blocks'],image,persist)
            record['after']=await read.status_snapshot(session)
            require(trace.admit_quiescent(record['after'],0) is False,'PIN-off state did not persist')
            raw=await session.service(4664,22);require(len(raw)==16,'Four authentication counters required')
            record['attempts_after']=list(struct.unpack('<4I',raw))
            require(record['attempts_after']==record['attempts_before'],'Authentication counters changed')
            await hub.close(session)
            await observer.saved_logs(hub,run,record,persist)
            record['startup_classification']=observer.classifier.classify(run,record)
            record['pin_off_persistence_verified']=True
            record['startup_accepted']=observer.classifier.accepted(record['startup_classification'])
            record['status']='PIN_OFF_PERSISTENCE_AND_EXACT_IMAGE_VERIFIED_READ_ONLY'
        finally:
            errors=[]
            for session in list(hub.sessions.values()):
                try:await asyncio.wait_for(hub.close(session),2)
                except Exception as error:errors.append(type(error).__name__)
            await client.stop_notify(read.READ)
            record['link_close_errors']=errors;persist()
        require(not record['link_close_errors'],'Read-only cleanup incomplete')


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--execute',action='store_true');args=parser.parse_args(argv)
    if not args.execute:print('OFFLINE_PIN_OFF_READ_ONLY_FOLLOWUP_NO_HARDWARE');return 0
    image,original=preparation()
    with read.NativeOperationGate(threading.Lock(),read.ReadOnlyJobs(read.APP_PRIVATE/'observations.sqlite3'),read.APP_PRIVATE/'native-activity.lock'):
        observer.pico_absent()
        run=PRIVATE/('read-only-followup-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'));run.mkdir()
        trace.durable_claim(CLAIM,dict(run=str(run),scope='Public reads, temporary keep-alive, no reset/auth/log controls or replay'))
        record=dict(status='PIN_OFF_READ_ONLY_FOLLOWUP_PENDING',parent_result_sha256=sha256((PARENT/'result.json').read_bytes()).hexdigest(),
            baseline_files=original['baseline_files'],baseline_log_sequence=original['baseline_log_sequence'],
            attempts_before=original['attempts_before'],after_blocks=[],restart_commands=0,firmware_actions=0,
            pin_requests=0,settings_writes=0,motion_requests=0,logging_controls=0)
        try:asyncio.run(asyncio.wait_for(capture(run,record,image),240));code=0
        except Exception as error:record.update(status='PIN_OFF_READ_ONLY_FOLLOWUP_STOPPED',error_type=type(error).__name__,traceback=traceback.format_exc());code=1
        save(run/'result.json',record);print(json.dumps(dict(status=record['status'],run=str(run))));return code


if __name__=='__main__':raise SystemExit(main())
