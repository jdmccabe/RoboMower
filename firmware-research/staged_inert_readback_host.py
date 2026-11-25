"""Offline by default; verify staged inert bytes before any payload handoff."""
import argparse
from datetime import datetime,timezone
import json
from pathlib import Path
import shutil
import struct
import subprocess
import first_write_host as proven
import spi_header_capture_host as header
import owner_inert_stage as stage

ROOT,PRIVATE=stage.ROOT,stage.PRIVATE
SOURCES=('staged_inert_readback_host.py','staged_inert_readback.tcl',
         'test_staged_inert_readback.py','test_staged_inert_readback.tcl')
LIVE_STAGE=PRIVATE/'staging-live-20261025T025515891793Z/result.json'

def validate_preparation():
    header.validate_preparation();files,_=stage.validate_preparation()
    accepted=json.loads(LIVE_STAGE.read_text())
    stage.package.require(accepted.get('status')=='NATIVE_SIGNED_INERT_STAGING_ACKNOWLEDGED_READBACK_PENDING'
        and accepted.get('stage_acknowledged') is True and accepted.get('logout_verified') is True
        and accepted.get('final_login_level')=='00','Accepted inert staging required')
    plan=json.loads((PRIVATE/'staged-readback-plan.json').read_text())
    for name in SOURCES:
        stage.package.require(header.sha(ROOT/name)==plan['sources'][name],'Readback source changed: '+name)
    for name,expected in plan['proofs'].items():
        stage.package.require(header.sha(PRIVATE/name)==expected,'Readback proof changed: '+name)
    return files[stage.package.PAYLOAD_NAME],plan

def verify(run,log,payload):
    required=('STAGED_READBACK_HEADER_EXACT_BEFORE_BODY_READ','STAGED_READBACK_FULL_PAYLOAD_EXACT_BEFORE_HANDOFF',
              'STAGED_READBACK_NORMAL_APPLICATION_RESUMED','STAGED_READBACK_DEBUG_RESTORED_NO_INSTALLER_EXECUTION')
    stage.package.require(all(log.splitlines().count(x)==1 for x in required)
        and 'STAGED_READBACK_STOPPED_KEEP_POWER_AND_PICO_CONNECTED' not in log,'Readback completion/cleanup missing')
    raw=(run/'staged-header.bin').read_bytes();fields=struct.unpack('<6I',raw)
    stage.package.require(fields[:3]==(1,len(payload),sum(payload)) and fields[3]<=255
        and fields[4]==24 and fields[5]==sum(raw[:20]),'Staged header differs')
    stage.package.require((run/'staged-payload.bin').read_bytes()==payload,'Full staged payload differs')
    return {'header_hex':raw.hex(),'header_fields':fields,'bytes':len(payload),
            'sha256':stage.package.digest(payload),'installer_executed':False}

def command(run,payload):
    return [str(proven.EXE),'-s',str(proven.TOOL/'openocd/scripts'),'-s',str(ROOT),'-f',str(proven.CFG),
            '-f',str(ROOT/'staged_inert_readback.tcl'),'-c',
            f'init; mower_staged_inert_readback {proven.tcl_path(run)} {sum(payload)}; shutdown']

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--execute',action='store_true');p.add_argument('--owner-ready',action='store_true')
    args=p.parse_args(argv);payload,plan=validate_preparation()
    if not args.execute:print('OFFLINE_STAGED_READBACK_VERIFIED_NO_USB_OR_MOWER_ACCESS');return 0
    stage.package.require(args.owner_ready,'Owner physical readiness required')
    inventory=proven.probe_inventory();validate_preparation()
    run=PRIVATE/('staged-readback-live-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'));run.mkdir()
    (run/'expected-payload.bin').write_bytes(payload);snap=run/'source-snapshot';snap.mkdir()
    for name in SOURCES:shutil.copyfile(ROOT/name,snap/name)
    record={'status':'PREPARED_STAGED_INERT_READBACK','preparation':plan,'usb_inventory':inventory,'installer_executed':False}
    def save():stage.save(run/'result.json',record)
    save();print('RUN_DIRECTORY='+str(run),flush=True)
    with (run/'openocd.log').open('wb') as out:
        process=subprocess.Popen(command(run,payload),cwd=ROOT,stdout=out,stderr=subprocess.STDOUT,
                    creationflags=getattr(subprocess,'CREATE_NEW_PROCESS_GROUP',0))
        record.update(status='RUNNING_KEEP_POWER_AND_PICO_CONNECTED',openocd_pid=process.pid);save()
        code=process.wait()  # No forced termination, retry or automatic restore.
    record.update(native_exit_code=code,log_sha256=header.sha(run/'openocd.log'))
    try:
        stage.package.require(code==0,'Native readback failed; inspect held state before recovery')
        record['readback']=verify(run,(run/'openocd.log').read_text(errors='replace'),payload)
        record['status']='SIGNED_INERT_STAGE_FULL_READBACK_VERIFIED_NORMAL_APP_RESTORED_NOT_EXECUTED'
        save();print(record['status']);return 0
    except Exception as error:
        record.update(status='STOPPED_REVIEW_REQUIRED_KEEP_POWER_AND_PICO_CONNECTED',error=str(error));save();print(record['status']+': '+str(error));return 1

if __name__=='__main__':raise SystemExit(main())
