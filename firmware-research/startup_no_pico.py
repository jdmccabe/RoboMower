"""One ordinary wireless restart without an active PC debug connection.

No firmware upload/staging/write, MCU debug connection, halt or reset override.
Native NormalRestart is sent once. Subsequent connection attempts are read-only.
Existing source files and all failed evidence are preserved.
Probe may be detached, or wall-powered/passive with signal leads unchanged;
these modes are recorded separately and neither opens a USB debug interface.
"""
import argparse
import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import subprocess
import time
import gzip
import traceback
from bleak import BleakClient, BleakScanner
from ble_files import FilesSession
from ble_status import READ, frame
from ble_tls_trust_test import TrustSession, ADDRESS
from ble_service_read import service_key
from inert_handoff_host import send_restart_once
from ram_flash_host import keep_awake
import ram_worker_package as package

ROOT, PRIVATE = package.ROOT, package.PRIVATE
VERSION = '40.16_Main-App-P21NA_112.3'
CLAIM = PRIVATE/'startup-no-pico-restart-claim.json'
SOURCES = ('startup_no_pico.py', 'test_startup_no_pico.py')
QUERIES = (('node_version',96,0),('serial',4698,10),('battery',4106,20),
           ('fota_state',5296,6),('connection',5296,7),('auto_apply',5296,31),('apply_later',5296,38))
LOG = re.compile(r'LogMultiFile/debug_(\d+)\.log\.gzip\Z')
LOG_SEQUENCE = re.compile(r'LogMultiFile/debug_(\d+)\.log(?:\.gzip)?\Z')

def save(path, value): path.write_text(json.dumps(value,indent=2))

def admit(queries):
    package.require(len(queries)==7 and all(x.get('result')==0 for x in queries), 'Complete live read gate required')
    package.require(queries[0].get('text')==VERSION and queries[1].get('value')==123456789, 'Mower identity differs')
    package.require(20<=queries[2].get('value',0)<=100, 'Battery below20%')
    package.require([x.get('value') for x in queries[3:]]==[1,0,0,0], 'Idle FOTA with automatic application off required')

def preparation():
    package.validate_preparation()
    accepted=json.loads((PRIVATE/'wireless-fixed-write-restore-20261030.json').read_text())
    package.require(accepted['status']=='FIXED_WIRELESS_DIAGNOSTIC_AND_EXACT_RESTORE_VERIFIED_WITH_MANUAL_PIN'
        and accepted['owner_screen_normal'] is True and accepted['current_full_image_sha256']==package.BASE, 'Accepted restored baseline required')
    header=PRIVATE/accepted['erased_header']
    package.require((header/'spi-header.bin').read_bytes()==b'\xff'*24, 'Accepted empty installer header required')
    plan=json.loads((PRIVATE/'startup-no-pico-plan.json').read_text())
    for name,digest in plan['sources'].items():
        package.require(package.sha((ROOT/name).read_bytes())==digest,'Startup source changed: '+name)
    for name,digest in plan['proofs'].items():
        package.require(package.sha((PRIVATE/name).read_bytes())==digest,'Startup proof changed: '+name)
    return plan

def pico_absent():
    # Host inventory only. No libusb/CMSIS-DAP/OpenOCD interface is opened.
    command="$ErrorActionPreference='Stop'; Get-PnpDevice -PresentOnly -ErrorAction Stop | Where-Object {$_.InstanceId -like '*VID_2E8A&PID_000C*'} | Select-Object FriendlyName,InstanceId | ConvertTo-Json -Compress"
    completed=subprocess.run(['powershell.exe','-NoProfile','-Command',command],capture_output=True,text=True,check=True)
    package.require(not completed.stdout.strip(), 'Pico USB is still present; no restart permitted')

class StartupSession(TrustSession,FilesSession): pass

async def close(client,session,record):
    for name,action in (('link',session.close_link),('notifications',lambda:client.stop_notify(READ))):
        try: await action()
        except Exception as error:record.setdefault('connection_cleanup',[]).append(name+': '+type(error).__name__+': '+str(error))

async def linked(client):
    session=StartupSession(client);await client.start_notify(READ,session.receive)
    await asyncio.sleep(5)
    try:
        await session.read_status('Main',40,queries=QUERIES)
    except Exception as error:
        # Authentication has not started; these are only link/status frames.
        error.add_note('Initial linked status: '+json.dumps(session.report))
        raise
    admit(session.report['queries'])
    await keep_awake(session)
    return session

async def listing(session):
    await session.list_files()
    package.require(session.report.get('listing_terminal_result')==1 and session.report.get('close_listing_result')==0,
                    'Complete closed listing required')
    return [dict(x) for x in session.report['files']]

def last_log(files):
    return max((int(LOG_SEQUENCE.fullmatch(x['path'])[1]) for x in files if LOG_SEQUENCE.fullmatch(x['path'])),default=-1)

async def version_only(session):
    request=frame(session.channel,b'\0\xaf'+bytes.fromhex('600000000000'))
    response=await session.exchange(request,lambda p:len(p)>=21 and p[10:16]==b'\1\xaf'+bytes.fromhex('60000000'))
    package.require(len(response)==int.from_bytes(response[17:19],'little')+21 and response[16]==0,
                    'Version response invalid')
    package.require(response[19:-2].rstrip(b'\0').decode('ascii')==VERSION,'Node changed during observation')

async def restart_once(session,run,record,persist):
    package.require(not record.get('restart_transmission_begun'),'Restart already attempted')
    admit(session.report['queries'])
    await session.authenticate_service(service_key(ROOT/'private/tif-decompiled/TifBase.Robotics.MowerInterface.G4/Security.cs'))
    with CLAIM.open('x') as out: json.dump({'run':str(run),'scope':'One normal restart, never replay; no installer or firmware write'},out)
    await send_restart_once(session,record,persist)

async def observe(run,baseline,record,persist,seconds=60):
    end=time.monotonic()+180
    attempt=0
    while time.monotonic()<end:
        attempt+=1
        capture_started=False
        print('READ_ONLY_RECONNECT='+str(attempt),flush=True)
        try:
            device=await BleakScanner.find_device_by_address(ADDRESS,timeout=5)
            package.require(device is not None,'Radio not found')
            async with BleakClient(device,timeout=12,pair=False,winrt={'use_cached_services':False,'address_type':'public'}) as client:
                session=await linked(client)
                try:
                    stable=time.monotonic();checks=0
                    while time.monotonic()-stable<seconds:
                        await version_only(session);checks+=1
                        if checks%6==0:await keep_awake(session)
                        await asyncio.sleep(5)
                    capture_started=True
                    files=await listing(session);save(run/'files-after.json',files)
                    selected=sorted([f for f in files if f['type']==0 and LOG.fullmatch(f['path'])
                                     and int(LOG.fullmatch(f['path'])[1])>baseline],key=lambda f:int(LOG.fullmatch(f['path'])[1]))
                    package.require(0<len(selected)<=20,'Startup log window missing or exceeds bounded snapshot')
                    total=0;boots=[];record['downloaded_logs']=[]
                    for item in selected:
                        package.require(0<item['size']<=65536 and total+item['size']<=512*1024,'Log read budget exceeded')
                        await keep_awake(session)
                        output=run/item['path'].replace('/','__')
                        await session.read_file(item['path'],item['size'],output)
                        text=gzip.decompress(output.read_bytes()).decode('utf-8',errors='replace')
                        output.with_suffix('.txt').write_text(text)
                        boots.extend({'file':item['path'],'line':line} for line in text.splitlines() if '/InstallerResult.c/109/' in line)
                        total+=item['size'];record['downloaded_logs'].append({'name':item['path'],'bytes':item['size'],'sha256':package.sha(output.read_bytes())})
                    record.update(stable_version_checks=checks,main_startup_markers=boots,
                        status='NO_ACTIVE_PROBE_NORMAL_RESTART_STABLE_SINGLE_MAIN_START' if len(boots)==1 else 'NO_ACTIVE_PROBE_NORMAL_RESTART_LOG_REVIEW_REQUIRED')
                    persist();return
                finally:await close(client,session,record)
        except Exception as error:
            record.setdefault('read_only_observation_errors',[]).append({'attempt':attempt,'error':type(error).__name__+': '+str(error)})
            if capture_started:raise  # Preserve a partial file snapshot; never overwrite or repeat it.
            persist();await asyncio.sleep(3)
    raise RuntimeError('No stable observed application within180s; no restart retry')

async def execute(run,record):
    persist=lambda:save(run/'result.json',record)
    try:
        device=await BleakScanner.find_device_by_address(ADDRESS,timeout=10)
        package.require(device is not None,'Mower not found')
        async with BleakClient(device,timeout=15,pair=False,winrt={'use_cached_services':False,'address_type':'public'}) as client:
            session=await linked(client)
            try:
                files=await listing(session);save(run/'files-before.json',files)
                baseline=last_log(files);package.require(baseline>=0,'Known startup log sequence required')
                record['baseline_log_sequence']=baseline;record['battery_percent']=session.report['queries'][2]['value'];persist()
                try:await restart_once(session,run,record,persist)
                except Exception as error:
                    record['restart_send_error']=type(error).__name__+': '+str(error);persist()
                    if not record.get('restart_transmission_begun'):raise
            finally:
                if not record.get('restart_transmission_begun'):
                    try:await session.service(4664,15)
                    except Exception as error:record['logout_error']=str(error)
                await close(client,session,record)
        print('ONE_RESTART_SENT_ENTER_LOCAL_PIN_IF_ASKED',flush=True)
        await observe(run,baseline,record,persist)
        return 0
    except Exception as error:
        record.update(status='STOPPED_NO_RESTART_RETRY_KEEP_POWER',error=type(error).__name__+': '+str(error),traceback=traceback.format_exc());return 1
    finally:persist()

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute',action='store_true');parser.add_argument('--owner-ready',action='store_true')
    parser.add_argument('--probe-mode',choices=('detached','passive-powered'))
    args=parser.parse_args(argv);plan=preparation()
    if not args.execute:print('OFFLINE_NO_PICO_STARTUP_OBSERVER_VALIDATED_NO_HARDWARE_ACCESS');return 0
    package.require(args.owner_ready and args.probe_mode,'Owner confirmation of stopped, isolated, no-PC-probe setup required')
    package.require(not CLAIM.exists(),'Prior restart attempt requires review; never replay')
    pico_absent()
    run=PRIVATE/('startup-no-pico-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'));run.mkdir()
    record={'status':'PREPARED_ONE_NORMAL_RESTART_NO_INSTALLER','owner_ready':True,
            'probe_mode':args.probe_mode,'pico_disconnected':args.probe_mode=='detached',
            'preparation':plan,'restart_transmission_begun':False}
    save(run/'result.json',record);print('RUN_DIRECTORY='+str(run),flush=True)
    result=asyncio.run(execute(run,record));print(record['status'],flush=True);return result

if __name__=='__main__':raise SystemExit(main())
