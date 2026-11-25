"""Three bounded LAN sessions: fingerprints, diagnostic upload, restore upload.

Uses the already tested file-transfer implementation with a separate pinned
package provider. No installer/staging/reset/motion RPC exists in this tool.
PIN is accepted only via stdin after explicit --execute.
"""
import argparse
import asyncio
import importlib.util
import json
from pathlib import Path
import re
import socket
import struct
import sys
import threading
import time
from types import SimpleNamespace
from bleak import BleakClient,BleakScanner
from ble_status import READ,frame
from ble_service_read import service_key
from ble_tls_trust_test import TrustSession,ADDRESS
from wifi_file_probe import Wire
import wifi_transport_capture as capture
import prepare_verified_workers as package
import wireless_verifier_host as verifier
import startup_no_pico as startup

ROOT,PRIVATE=package.ROOT,package.PRIVATE
ROUNDS=('fingerprints','diagnostic','restore')
SOURCES=('verified_worker_upload.py','verified_worker_pin_form.py','test_verified_worker_upload.py','test_owner_inert_upload.py',
         'ram_worker_upload.py','wifi_file_probe.py','wifi_transport_capture.py','wifi_link_probe.py',
         'ble_status.py','ble_operator_check.py','ble_tls_trust_test.py','ble_service_read.py',
         'startup_no_pico.py','ram_flash_host.py','owner_inert_stage.py','local_pin_form.py',
         'prepare_verified_workers.py','wireless_verifier_host.py','prepare_wireless_verifier.py',
         'allow_wifi_transport.ps1')
PROOFS=('readback-connected-idle-passing-v3.txt','pre-signing-qualification.json','recovery-plan.json',
        'packages/manifest.json','packages/signatures.json')

def signed_bundle(mode):return package.bundle(mode,signed=True)
def transfer_template():
    spec=importlib.util.spec_from_file_location('_verified_worker_file_transfer',ROOT/'ram_worker_upload.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    module.package=SimpleNamespace(ROOT=ROOT,PRIVATE=PRIVATE,SPECS=package.SPECS,bundle=signed_bundle,
        require=package.require,sha=package.sha,validate_preparation=package.validate_preparation)
    module.ROOT=ROOT;module.PRIVATE=PRIVATE
    return module

def checksum_parameters(offset):
    package.require(type(offset) is int and 0<=offset<0x200000 and offset%0x4000==0,'Fixed firmware block required')
    return b'\1\1\0'+verifier.builder.PREFIX+f'{offset:06x}'.encode()+b'\0'

class VerifiedWire(Wire):
    def __init__(self,conn,server,deadline,mode):
        super().__init__(conn,server,deadline);package.require(mode in ROUNDS,'Fixed LAN round required');self.mode=mode
    def rpc(self,major,minor,data):
        if (major,minor) not in ((4698,10),(5826,1)):
            package.require(self.mode in package.SPECS,'Fingerprint session cannot change files')
            return super().rpc(major,minor,data)
        if (major,minor)==(4698,10):package.require(data==b'','Only serial getter allowed')
        else:
            package.require(self.mode=='fingerprints' and data in {checksum_parameters(o) for o in range(0,0x200000,0x4000)},
                            'Only fixed read-only block fingerprints allowed')
        self.requests+=1;package.require(self.requests<=1800,'Request budget exceeded')
        self.transaction=self.transaction%255+1;transaction=self.transaction
        self.last_rpc=dict(major=major,minor=minor,transaction=transaction,input_size=len(data))
        started=time.monotonic()
        self.send(frame(self.channel,bytes((0,transaction))+struct.pack('<HHH',major,minor,len(data))+data))
        while True:
            packet=self.receive(started+5);p=packet[10:-2]
            if (int.from_bytes(packet[4:8],'little')!=self.channel or packet[8]!=1 or len(p)<9
                or p[:2]!=bytes((1,transaction)) or p[2:6]!=struct.pack('<HH',major,minor)):continue
            package.require(len(p)==9+int.from_bytes(p[7:9],'little'),'LAN reply length differs')
            self.max_round_trip=max(self.max_round_trip,time.monotonic()-started)
            return p[6],p[9:]

def transfer_round(wire,mode,report,template):
    wire.handshake();verify_serial(wire.rpc)
    if mode=='fingerprints':wifi_fingerprints(wire.rpc,report)
    else:template.upload(wire.rpc,signed_bundle(mode)['files'],report,wire.begin_cleanup,verify_readback=False)

def verify_serial(rpc):
    result,body=rpc(4698,10,b'')
    package.require(result==0 and body==struct.pack('<I',123456789),'LAN mower serial differs; no file operation allowed')

def wifi_fingerprints(rpc,report):
    image=package.BASELINE.read_bytes();report.update(expected_full_image_sha256=package.BASE_SHA,blocks=[])
    for offset in range(0,0x200000,0x4000):
        result,data=rpc(5826,1,checksum_parameters(offset))
        package.require(result==0 and len(data)==36 and data[:4]==b'\x20\0\0\0','Wi-Fi fingerprint rejected or malformed')
        digest=package.sha(image[offset:offset+0x4000]);package.require(data[4:].hex()==digest,'Wi-Fi installed image differs at '+hex(offset))
        report['blocks'].append(dict(offset=offset,sha256=digest))
    verifier.check_blocks(report['blocks'],image);report['status']='ALL_128_FIRMWARE_BLOCKS_VERIFIED_OVER_WIFI'

class Server(capture.RawServer):
    def __init__(self,run,bind,port,client_ip):
        super().__init__(run,bind,port,client_ip);self.finished=threading.Event()
        self.round_started=[threading.Event() for _ in ROUNDS];self.round_finished=[threading.Event() for _ in ROUNDS]
    def serve(self):
        report=dict(status='LAN_TRANSFER_PENDING',rounds=[],files=[],retained_files=[],installer_staged=False,reset_requested=False)
        try:
            template=transfer_template()
            with socket.socket() as listener:
                listener.bind((self.bind,self.port));listener.listen(1);listener.settimeout(.5);self.ready.set()
                for index,mode in enumerate(ROUNDS):
                    deadline=time.monotonic()+120
                    while True:
                        package.require(not self.stop.is_set() and time.monotonic()<deadline,'No mower connection in bounded round')
                        try:conn,peer=listener.accept()
                        except socket.timeout:continue
                        if peer[0]!=self.client_ip:conn.close();continue
                        break
                    item=dict(mode=mode);report['rounds'].append(item);self.round_started[index].set()
                    with conn:
                        conn.settimeout(.5);wire=VerifiedWire(conn,self,time.monotonic()+45,mode)
                        transfer_round(wire,mode,item,template)
                        if mode!='fingerprints':
                            report['files'].extend(item['files']);report['retained_files'].extend(item['retained_files'])
                        item.update(seconds=round(time.monotonic()-wire.started,3),requests=wire.requests,tx=wire.tx,rx=wire.rx,last_rpc=wire.last_rpc)
                    capture.save(self.run/'upload-result.json',report);self.round_finished[index].set()
                report['status']='WIFI_FINGERPRINTS_AND_BOTH_PACKAGE_UPLOADS_PASSED_BLE_READBACK_PENDING'
        except Exception as error:
            self.error=type(error).__name__+': '+str(error);report.update(status='LAN_TRANSFER_STOPPED_NO_STAGE_OR_RESET',error=self.error)
        finally:
            capture.save(self.run/'upload-result.json',report);self.ready.set();self.finished.set()

class Connection(TrustSession):
    async def check(self,pin):
        counts=await self.request(4664,22)
        package.require(len(counts)==16 and struct.unpack('<4I',counts)[3]>0,'No safe PIN attempt')
        try:
            self.report['pin_submitted_once']=True
            await self.request(4664,4,struct.pack('<H',pin),secret=True)
            package.require(await self.request(4664,0) in (b'\1',b'\3'),'Owner authentication not accepted; no retry')
            self.report['checks_sent']=0
            for index in range(len(ROUNDS)):
                if not self.server.round_started[index].is_set():
                    # The native reconnect took14s in the retained live run;
                    # ten seconds rejected an already progressing transfer.
                    idle_deadline=time.monotonic()+60
                    while not self.server.round_started[index].is_set() and time.monotonic()<idle_deadline:
                        state=await self.request(5296,6);connection=await self.request(5296,7)
                        if state==b'\1' and connection==b'\0':break
                        await asyncio.sleep(.5)
                    if not self.server.round_started[index].is_set():
                        package.require(state==b'\1' and connection==b'\0','Previous LAN round did not close')
                        package.require(await self.request(4664,0) in (b'\1',b'\3'),'Owner session expired; no PIN retry')
                        self.report['checks_sent']+=1;await self.request(5296,8)
                for _ in range(30):
                    if self.server.round_finished[index].is_set() or self.server.finished.is_set():break
                    await asyncio.sleep(5);await self.request(5296,6)
                package.require(self.server.round_finished[index].is_set() and not self.server.error,'Bounded LAN round failed')
        finally:await self.request(4664,15)

async def connect(run,target,server,pin=None,restore_only=False):
    device=await BleakScanner.find_device_by_address(ADDRESS,timeout=8);package.require(device is not None,'Mower unavailable')
    async with BleakClient(device,timeout=12,pair=False,winrt={'use_cached_services':False,'address_type':'public'}) as client:
        session=Connection(client);session.target=target;session.server=server;await client.start_notify(READ,session.receive)
        try:
            await asyncio.sleep(5);await session.read_status('Main',40,queries=startup.QUERIES);startup.admit(session.report['queries'])
            await startup.keep_awake(session)
            key=service_key(ROOT/'private/tif-decompiled/TifBase.Robotics.MowerInterface.G4/Security.cs')
            if restore_only:await session.restore(key,run)
            else:await session.experiment(key,pin,run)
        finally:
            await startup.close(client,session,{})
            capture.save(run/('restore-report.json' if restore_only else 'mower-report.json'),
                         {k:v for k,v in session.report.items() if k not in ('sent_packets','received_chunks')})

def admit_readback(queries):
    # Native Fota.cs defines2 as Connected, while state1 is Idle. A saved-file
    # read can coexist with an idle connection; staging/erase gates still require
    # connection0. Never admit an active or pending native software installation.
    package.require(len(queries)==7 and all(x.get('result')==0 for x in queries),'Complete readback status required')
    package.require(queries[0].get('text')==startup.VERSION and queries[1].get('value')==123456789,'Readback identity differs')
    package.require(20<=queries[2].get('value',0)<=100,'Readback battery below20%')
    package.require(queries[3].get('value')==1 and queries[4].get('value') in (0,2)
        and [x.get('value') for x in queries[5:]]==[0,0],'Readback requires idle FOTA and automatic installation off')

async def independent_readback(run):
    from ram_flash_host import WorkerSession
    from owner_inert_stage import verify_files
    contents={n:d for mode in package.SPECS for n,d in signed_bundle(mode)['files'].items()}
    device=await BleakScanner.find_device_by_address(ADDRESS,timeout=8);package.require(device is not None,'Mower unavailable for readback')
    async with BleakClient(device,timeout=12,pair=False,winrt={'use_cached_services':False,'address_type':'public'}) as client:
        spec=signed_bundle('diagnostic');spec['files']=contents;session=WorkerSession(client,spec)
        await client.start_notify(READ,session.receive);report=json.loads((run/'upload-result.json').read_text())
        failure=cleanup_failure=None;auth_started=False;report['readback_phase']='LINK_STATUS_PENDING'
        try:
            await asyncio.sleep(5);await session.read_status('Main',40,queries=startup.QUERIES);admit_readback(session.report['queries'])
            report['battery_percent']=session.report['queries'][2]['value'];await startup.keep_awake(session)
            report['readback_phase']='SERVICE_LOGIN_PENDING';auth_started=True
            await session.authenticate_service(service_key(ROOT/'private/tif-decompiled/TifBase.Robotics.MowerInterface.G4/Security.cs'))
            report['readback_phase']='COMPLETE_FILES_PENDING'
            await verify_files(session,contents,report)
            report.update(status='WIFI_FINGERPRINTS_AND_SIGNED_PACKAGES_COMPLETE_BLE_READBACK_PASSED_NOT_STAGED',readback_transport='Bluetooth')
            report['readback_phase']='FILES_VERIFIED_LOGOUT_PENDING'
        except Exception as error:
            failure=error;report['readback_primary_error']=type(error).__name__+': '+str(error)
            raise
        finally:
            try:
                if auth_started:
                    await session.service(4664,15);report['readback_final_login_level']=(await session.service(4664,0)).hex()
                    package.require(report['readback_final_login_level']=='00','Readback logout differs')
            except Exception as error:
                cleanup_failure=error;report['readback_logout_error']=type(error).__name__+': '+str(error)
            finally:
                report['readback_session']={k:v for k,v in session.report.items() if k not in ('sent_packets','received_chunks')}
                await startup.close(client,session,report);capture.save(run/'upload-result.json',report)
            if cleanup_failure is not None and failure is None:raise cleanup_failure

def validate_plan(plan):
    package.require(plan['status']=='THREE_SESSION_TRANSFER_OFFLINE_QUALIFIED_NOT_EXECUTED'
        and plan['baseline_sha256']==package.BASE_SHA and plan['rounds']==list(ROUNDS)
        and set(plan['sources'])==set(SOURCES) and set(plan['proofs'])==set(PROOFS),
        'Complete fixed transfer qualification required')
    for name,digest in plan['sources'].items():package.require(package.sha((ROOT/name).read_bytes())==digest,'Transfer source changed '+name)
    for name,digest in plan['proofs'].items():package.require(package.sha((PRIVATE/name).read_bytes())==digest,'Transfer proof changed '+name)
    proof=(PRIVATE/'readback-connected-idle-passing-v3.txt').read_text().replace('\r\n','\n')
    package.require('Ran 15 tests' in proof and '\nOK\n' in proof and 'FAILED' not in proof,'Transfer offline checks must pass')

def validate_run(run):
    package.validate_preparation();run=run.resolve(strict=True)
    package.require(run.is_relative_to(PRIVATE.resolve()),'Prepared private transfer run required')
    config=json.loads((run/'test-config.json').read_text())
    package.require(config['mode']=='private-lan' and config['probe']=='verified-worker-upload'
        and config['bind']=='192.168.50.10' and config['client_ip']=='192.168.50.20'
        and type(config['port']) is int and 1024<=config['port']<=65535,'Fixed verified LAN target required')
    validate_plan(json.loads((run/'transfer-plan.json').read_text()))
    return config

async def execute(run,pin):
    config=validate_run(run)
    package.require(not any((run/n).exists() for n in ('mower-report.json','endpoint-rollback.json','transfer-attempt.json')),
                    'Prior transfer requires review; never replay')
    firewall=json.loads((run/'firewall-state.json').read_text(encoding='utf-8-sig'))
    package.require(firewall.get('phase')=='ready' and not(run/'stop-firewall').exists(),'Scoped firewall not ready')
    with (run/'transfer-attempt.json').open('x') as out:json.dump(dict(scope='One PIN login, one fingerprint round, two file-only uploads; no replay'),out)
    server=Server(run,config['bind'],config['port'],config['client_ip']);thread=threading.Thread(target=server.serve);thread.start()
    target=config['bind'].encode().ljust(100,b'\0')+struct.pack('<H',config['port']);success=False
    try:
        await asyncio.to_thread(server.ready.wait,10);package.require(server.ready.is_set() and not server.error,'Listener not ready')
        await connect(run,target,server,pin)
        package.require(server.finished.is_set() and not server.error,'LAN rounds incomplete')
        await independent_readback(run);success=True
    except Exception as error:
        capture.save(run/'test-error.json',dict(error=type(error).__name__+': '+str(error)))
        if (run/'endpoint-rollback.json').exists() and not(run/'rollback-status.json').exists():await connect(run,target,server,restore_only=True)
    finally:
        server.stop.set();await asyncio.to_thread(thread.join,12);(run/'stop-firewall').touch()
    return 0 if success else 1

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--run',type=Path,required=True);parser.add_argument('--execute',action='store_true')
    args=parser.parse_args();validate_run(args.run)
    if not args.execute:print('OFFLINE_TRANSFER_PLAN_VALIDATED_NO_NETWORK_OR_PIN_ACCESS');raise SystemExit(0)
    text=sys.stdin.readline().strip();package.require(re.fullmatch('[0-9]{4}',text) is not None,'Four-digit PIN through stdin required')
    pin=int(text);del text
    try:raise SystemExit(asyncio.run(execute(args.run,pin)))
    finally:pin=None
