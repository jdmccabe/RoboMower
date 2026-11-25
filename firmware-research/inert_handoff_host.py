"""One wireless restart into the exact inert stage, observed by Pico.

Offline by default. No staging, programming, package injection or Pico reset.
An ambiguous restart transmission is never replayed.
"""
import argparse
import asyncio
from datetime import datetime,timezone
import json
from pathlib import Path
import shutil
import struct
import subprocess
from bleak import BleakClient,BleakScanner
from ble_status import READ,WRITE,frame
from ble_tls_trust_test import TrustSession,ADDRESS
from ble_service_read import service_key
import staged_inert_readback_host as rb

ROOT,PRIVATE=rb.ROOT,rb.PRIVATE
READBACK=PRIVATE/'staged-readback-live-20261025T030438492746Z'
SOURCES=('inert_handoff_host.py','inert_handoff.tcl','test_inert_handoff_host.py','test_inert_handoff.tcl')
CLAIM=PRIVATE/'inert-restart-attempt-claim.json'
FLASH=PRIVATE/'auth-artifacts/candidate-full.bin'

def validate_preparation():
    payload,_=rb.validate_preparation()
    record=json.loads((READBACK/'result.json').read_text())
    rb.stage.package.require(record.get('native_exit_code')==0
        and record.get('status')=='SIGNED_INERT_STAGE_FULL_READBACK_VERIFIED_NORMAL_APP_RESTORED_NOT_EXECUTED'
        and rb.header.sha(READBACK/'openocd.log')==record.get('log_sha256'),'Accepted full staged readback required')
    rb.verify(READBACK,(READBACK/'openocd.log').read_text(errors='replace'),payload)
    plan=json.loads((PRIVATE/'inert-handoff-plan.json').read_text())
    rb.stage.package.require(set(plan['sources'])==set(SOURCES),'Complete inert observer seal required')
    for name,expected in plan['sources'].items():
        rb.stage.package.require(rb.header.sha(ROOT/name)==expected,'Prepared inert source changed: '+name)
    for name,expected in plan['proofs'].items():
        rb.stage.package.require(rb.header.sha(PRIVATE/name)==expected,'Inert proof changed: '+name)
    return payload,plan

def entered_image(payload):
    data=bytearray(payload);struct.pack_into('<H',data,0,0xB6B6);struct.pack_into('<I',data,0x100,0x434F4458)
    return bytes(data)

async def send_restart_once(session,record,persist):
    rb.stage.package.require(not record.get('restart_transmission_begun'),'Restart may already have been sent; never replay')
    rb.stage.package.require(await session.service(4664,0)==b'\2','Service login required')
    request=session.prepare_request(frame(session.channel,b'\0\xaf'+struct.pack('<HHH',4562,0,0)))
    record.update(restart_transmission_begun=True,status='ONE_WIRELESS_RESTART_TRANSMISSION_BEGUN');persist()
    for offset in range(0,len(request),17):
        await session.client.write_gatt_char(WRITE,request[offset:offset+17],response=False)
    # The unchanged native restart never returns to its RPC adapter. Its
    # acknowledgement is not expected; observer evidence decides the outcome.
    record['restart_frame_transmitted']=True;persist()

def command(run):
    return [str(rb.proven.EXE),'-s',str(rb.proven.TOOL/'openocd/scripts'),'-s',str(ROOT),
            '-f',str(rb.proven.CFG),'-f',str(ROOT/'inert_handoff.tcl'),'-c',
            f'init; mower_inert_handoff {rb.proven.tcl_path(run)}; shutdown']

def verify(run,log,payload):
    markers=('INERT_OBSERVER_ARMED_NO_PICO_RESET','INERT_NATIVE_STAGE_FULL_BYTES_EXACT',
        'INERT_NATIVE_ENTRY_CONTEXT_VERIFIED','INERT_ENTRY_MARKER_AND_COMPLETE_RAM_VERIFIED',
        'INERT_RELEASE_SET_ONCE','INERT_WORKER_SOFTWARE_RESET_AND_RETAINED_FLAG_VERIFIED',
        'INERT_NORMAL_APPLICATION_RESUMED','INERT_COMPLETE_INTERNAL_FLASH_UNCHANGED',
        'INERT_OBSERVER_DEBUG_RESTORED_OPERATION_COMPLETE')
    rb.stage.package.require(all(log.splitlines().count(m)==1 for m in markers)
        and 'INERT_STOPPED_KEEP_POWER_AND_PICO_CONNECTED' not in log,'Inert execution/recovery/cleanup proof incomplete')
    for name,expected in (('before-handoff.bin',payload),('entered-ram.bin',entered_image(payload))):
        rb.stage.package.require((run/name).read_bytes()==expected,'Exact inert RAM evidence differs: '+name)
    rb.stage.package.require(rb.header.sha(run/'flash-after.bin')==rb.stage.package.IMAGE_SHA,'Internal flash changed')

async def execute(run,payload,record):
    persist=lambda:rb.stage.save(run/'result.json',record)
    process=None;output=None;session=None
    try:
        device=await BleakScanner.find_device_by_address(ADDRESS,timeout=10)
        rb.stage.package.require(device is not None,'Mower not found')
        async with BleakClient(device,timeout=15,pair=False) as client:
            session=TrustSession(client);await client.start_notify(READ,session.receive)
            try:
                await asyncio.sleep(5)
                await session.read_status(queries=(('node_version',96,0),('battery',4106,20),
                    ('fota_state',5296,6),('connection',5296,7)))
                version,battery,state,connection=session.report['queries']
                rb.stage.package.require(version.get('text')=='40.16_Main-App-P21NA_112.3'
                    and all(x.get('result')==0 for x in (version,battery,state,connection))
                    and 20<=battery.get('value',0)<=100 and state.get('value')==1
                    and connection.get('value')==0,'Live version/battery/idle gates failed')
                record['battery_percent']=battery['value'];persist()
                await session.authenticate_service(service_key(ROOT/'private/tif-decompiled/TifBase.Robotics.MowerInterface.G4/Security.cs'))
                output=(run/'openocd.log').open('wb')
                process=subprocess.Popen(command(run),cwd=ROOT,stdout=output,stderr=subprocess.STDOUT,
                    creationflags=getattr(subprocess,'CREATE_NEW_PROCESS_GROUP',0))
                record.update(status='OBSERVER_STARTING_NO_RESTART_SENT',openocd_pid=process.pid);persist()
                ready=False
                for _ in range(40):
                    if (run/'observer-ready').exists():ready=True;break
                    if process.poll() is not None:break
                    await asyncio.sleep(.25)
                rb.stage.package.require(ready and process.poll() is None,'Observer did not arm; no restart sent')
                with CLAIM.open('x') as claim:json.dump({'run':str(run),'scope':'At most one wireless normal restart into already verified inert stage'},claim)
                try:await send_restart_once(session,record,persist)
                except Exception as error:
                    record['restart_send_error']=type(error).__name__+': '+str(error);persist()
                    # No retry. A reset may have interrupted the last write;
                    # the already armed observer will establish what happened.
                record['native_exit_code']=await asyncio.to_thread(process.wait)
            finally:
                if process is not None and process.poll() is None:
                    record['native_exit_code']=await asyncio.to_thread(process.wait)
                if output is not None:output.close();output=None
                if not record.get('restart_transmission_begun'):
                    try:await session.service(4664,15)
                    except Exception as error:record['logout_error']=str(error)
                await session.close_link();await client.stop_notify(READ)
        rb.stage.package.require(record.get('native_exit_code')==0,'Native observer stopped; inspect held state before recovery')
        record['log_sha256']=rb.header.sha(run/'openocd.log')
        verify(run,(run/'openocd.log').read_text(errors='replace'),payload)
        record.update(status='INERT_WIRELESS_ACTIVATION_ENTRY_RELEASE_RESET_AND_UNCHANGED_FLASH_VERIFIED',
                      internal_flash_sha256=rb.stage.package.IMAGE_SHA,installer_executed=True,flash_programming=False)
        persist();return 0
    except Exception as error:
        record.update(status='STOPPED_REVIEW_REQUIRED_KEEP_POWER_AND_PICO_CONNECTED',error=type(error).__name__+': '+str(error))
        persist();return 1
    finally:
        if output is not None:output.close()
        persist()

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--execute',action='store_true');p.add_argument('--owner-ready',action='store_true')
    args=p.parse_args(argv);payload,plan=validate_preparation()
    if not args.execute:print('OFFLINE_INERT_HANDOFF_VERIFIED_NO_USB_OR_MOWER_ACCESS');return 0
    rb.stage.package.require(args.owner_ready,'Owner physical readiness required')
    inventory=rb.proven.probe_inventory();validate_preparation()
    rb.stage.package.require(not CLAIM.exists(),'Prior restart attempt requires review, never replay')
    run=PRIVATE/('inert-handoff-live-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'));run.mkdir()
    (run/'expected-payload.bin').write_bytes(payload);(run/'expected-entered.bin').write_bytes(entered_image(payload));shutil.copyfile(FLASH,run/'expected-flash.bin')
    snap=run/'source-snapshot';snap.mkdir()
    for name in SOURCES:shutil.copyfile(ROOT/name,snap/name)
    record={'status':'PREPARED_INERT_HANDOFF','preparation':plan,'usb_inventory':inventory,
            'restart_transmission_begun':False,'flash_programming':False}
    rb.stage.save(run/'result.json',record);print('RUN_DIRECTORY='+str(run),flush=True)
    code=asyncio.run(execute(run,payload,record));print(record['status'],flush=True);return code

if __name__=='__main__':raise SystemExit(main())
