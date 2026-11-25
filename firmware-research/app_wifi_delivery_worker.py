"""Explicit app delivery of a fixed signed pair. No staging, reboot or flash writes.

Offline by default. The active job, private stdin handoff and native file lease
are required before Bluetooth, a LAN listener or the temporary firewall prompt.
Existing files are verified or preserved. No ambiguous operation is replayed.
"""
import argparse
import asyncio
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import threading
import time

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent))
from app.server.commands import request_id
from app.server.firmware_executor import execute_job
from app.server.firmware_jobs import FirmwareJobs,current_contract,lan_network
from app.server.owner_pin import OwnerPinVault,validate_pin
from app.server.store import Store
from app_firmware_worker import FixedFirmwareDriver,configuration,now
from app_wifi_packages import PackageServer
from ble_tls_trust_test import ORIGINAL,TrustSession
from ble_status import READ
import no_keypad_install as host
import capture_firmware_preflight as checks

PRIVATE=ROOT.parent/'app/private'
require=host.require
PUBLIC_OPS={(96,0),(4698,10),(4106,20),(4586,2),(4586,6),(5000,25),(4736,1),(4674,1),(4674,2),(5826,1)}
PUBLIC_OPS|={(5296,n) for n in (6,7,31,38)}|{(4664,n) for n in (0,8,12)}
BLE_OPS=PUBLIC_OPS|{(4664,n) for n in (10,11,15,22)}|{(5296,4),(5296,5),(5296,8)}|{(4826,n) for n in (0,1,2,3,4,11,12,13)}


def delivery_session(base,record,persist):
    class Session(base):
        def prepare_request(self,packet):
            if packet[8]==1 and len(packet)>=20 and packet[10]==0:
                operation=struct.unpack_from('<HH',packet,12)
                require(operation in BLE_OPS,'Outside read/auth/owned-endpoint delivery operations.')
                if operation==(5296,8):
                    require(record['update_connection_requests_sent']==1 and record.get('operator_verified') is True
                        and not getattr(self,'update_frame_used',False) and packet[16:18]==b'\0\0',
                        'The one admitted update connection cannot be replayed.')
                    self.update_frame_used=True
            return super().prepare_request(packet)

        async def request(self,major,minor,data=b'',secret=False):
            operation=(major,minor)
            if operation==(4664,4):
                require(secret is True and len(data)==2 and record['operator_pin_requests_sent']==0
                    and record.get('endpoint_redirected') is True,'Only one private PIN login after the verified redirect.')
                record['operator_pin_requests_sent']=1;persist()
            elif operation==(5296,8):
                require(data==b'' and record['update_connection_requests_sent']==0 and record.get('operator_verified') is True,
                    'Only one update connection after verified operator login.')
                record['update_connection_requests_sent']=1;persist()
            else:require(operation in {(4664,0),(4664,15),(4664,22),(5296,6),(5296,7),(5296,31),(5296,38)} and not data,
                'Outside public operator-session observations.')
            return await TrustSession.request(self,major,minor,data,secret=secret)
    return Session


class WifiDeliveryDriver:
    # Reuse only the non-programming methods. This driver has no stage, restart
    # or installer-retirement method, even if a caller supplies the wrong phase.
    persist=FixedFirmwareDriver.persist
    connect=FixedFirmwareDriver.connect
    state=FixedFirmwareDriver.state
    disconnect=FixedFirmwareDriver.disconnect
    def __init__(self,job,pin=None,remember_pin=False):
        request_id(job['id']);self.job=job;self.declared,expected=current_contract(job)
        require(job.get('operation')=='wifi_delivery','A fixed Wi-Fi delivery job is required.')
        host.preparation();checks.local_packages();self.spec=host.package.bundle(job['mode'],signed=True)
        require(self.spec['name']==expected['name'] and all(sha256(data).hexdigest()==expected['files'][name]['sha256']
            and len(data)==expected['files'][name]['bytes'] for name,data in self.spec['files'].items()),'Signed delivery bytes differ.')
        self.before=next((image for image in (self.spec['before'],self.spec['target'])
            if sha256(image).hexdigest()==job['expected_before_sha256']),None)
        require(self.before is not None,'Only one of the qualified complete images may be preserved.')
        require(configuration(job['serial_number']).upper()==host.accepted.ADDRESS.upper(),'Mower Bluetooth configuration differs.')
        self.network=lan_network(job['network']);self.pin=validate_pin(pin) if pin is not None else None
        require(type(remember_pin) is bool,'Invalid PIN retention preference.');self.remember_pin=remember_pin
        self.run=PRIVATE/'firmware-jobs'/job['id'];self.run.mkdir(parents=True,exist_ok=False)
        self.firewall_run=ROOT/'private/app-wifi-deliveries'/job['id']
        self.record={'job_id':job['id'],'mode':job['mode'],'operation':'wifi_delivery','status':'APP_PACKAGE_DELIVERY_PREPARED',
            'expected_before_sha256':job['expected_before_sha256'],'expected_after_sha256':job['expected_before_sha256'],
            'installer_staged':False,'reset_requested':False,'firmware_program_requests':0,
            'operator_pin_requests_sent':0,'update_connection_requests_sent':0,'endpoint_change_attempted':False,
            'worker_sha256':sha256(Path(__file__).read_bytes()).hexdigest()}
        self.kernel=host.make_kernel(self.record)
        self.kernel.PassiveSession=delivery_session(host.accepted.PassiveSession,self.record,self.persist)
        self.client=self.session=None;self.authenticated=False;self.logout_attempted=False;self.restarting=False
        self.cached=False;self.server=self.thread=self.firewall_process=None;self.restore_attempted=False;self.closed=False
        source=self.run/'source-snapshot';source.mkdir()
        for name in (*host.SOURCES,'app_wifi_delivery_worker.py','app_wifi_packages.py','app_firmware_worker.py','allow_wifi_transport.ps1'):
            shutil.copy2(ROOT/name,source/name)
        self.persist()

    async def ble_logout(self):
        require(not self.logout_attempted,'Logout acknowledgement is ambiguous; do not replay it.')
        self.logout_attempted=True
        await self.session.service(4664,15)
        require(await self.session.service(4664,0)==b'\0','Bluetooth logout is unverified.')
        self.authenticated=False

    async def authenticate(self):
        self.logout_attempted=False;self.authenticated=True
        await FixedFirmwareDriver.authenticate(self)

    async def preflight(self):
        self.kernel.no_debugger();self.kernel.startup.pico_absent()
        await self.connect();await self.state(0)
        await self.kernel.fingerprint_image(self.session,self.before,self.record,'before_blocks',self.persist)
        await self.state(0);await self.authenticate()
        require(await self.session.service(5296,5)==ORIGINAL,'Existing FOTA endpoint differs; no redirect is allowed.')
        self.record['endpoint_original_verified']=True
        listed=await self.kernel.startup.listing(self.session)
        present={row['path'] for row in listed}&set(self.spec['files'])
        if present:
            require(present==set(self.spec['files']),'A partial existing package pair was preserved. Inspect its files before delivery.')
            await self.kernel.verify_files(self.session,self.spec['files'],self.record)
            self.cached=True;self.record['delivery']='already_cached'
            self.record.update(endpoint_restored=True,lan=None)
        else:
            require(self.pin is not None,'No files were changed. Enter or save the mower PIN to open its Wi-Fi connection.')
            self.record['delivery']='wifi_uploaded'
        await self.ble_logout();await self.state(0);self.persist()

    async def listener(self):
        if self.cached:return
        self.firewall_run.mkdir(parents=True,exist_ok=False)
        config={'mode':'private-lan',**self.network}
        (self.firewall_run/'test-config.json').write_text(json.dumps(config),encoding='utf-8')
        # Reuse the sealed helper. It checks the assigned PC address, constrains
        # the rule to this Python/IP/port/peer and removes it on stop or expiry.
        script=ROOT/'allow_wifi_transport.ps1'
        def quote(value):return "'"+str(value).replace("'","''")+"'"
        command=("$ErrorActionPreference='Stop'; $arguments=@('-NoProfile','-NonInteractive','-File',"
            +quote('"'+str(script)+'"')+",'-RunDirectory',"+quote('"'+str(self.firewall_run)+'"')+"); "
            "try {$p=Start-Process -FilePath powershell.exe -ArgumentList $arguments -Verb RunAs -WindowStyle Hidden -PassThru; "
            "$p.WaitForExit(); exit $p.ExitCode} catch {exit 1}")
        with (self.run/'firewall-launch.log').open('xb') as output:
            self.firewall_process=subprocess.Popen(['powershell.exe','-NoProfile','-NonInteractive','-Command',command],
                stdout=output,stderr=subprocess.STDOUT,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        for _ in range(120):
            path=self.firewall_run/'firewall-state.json'
            if path.exists():
                try:state=json.loads(path.read_text(encoding='utf-8-sig'))
                except (OSError,ValueError):await asyncio.sleep(.5);continue
                require(state.get('phase') in ('preflight','ready'),'Temporary firewall setup did not pass.')
                if state.get('phase')=='ready':break
            require(self.firewall_process.poll() is None,'Administrator approval was canceled or firewall setup failed.')
            await asyncio.sleep(.5)
        else:raise TimeoutError('Administrator approval was not completed in the setup window.')
        self.server=PackageServer(self.network,self.job['mode'],self.kernel.service_key(
            ROOT/'private/tif-decompiled/TifBase.Robotics.MowerInterface.G4/Security.cs'))
        self.thread=threading.Thread(target=self.server.serve,name='fixed-package-delivery');self.thread.start()
        require(await asyncio.to_thread(self.server.ready.wait,3) and not self.server.error,'The scoped LAN listener did not start.')

    async def redirect(self):
        if self.cached:return
        await self.state(0);await self.authenticate()
        self.session.target=self.network['bind'].encode().ljust(100,b'\0')+struct.pack('<H',self.network['port'])
        require(await self.session.service(5296,5)==ORIGINAL,'Vendor endpoint changed before the redirect.')
        self.record['endpoint_change_attempted']=True;self.persist()
        await self.session.service(5296,4,self.session.target)
        require(await self.session.service(5296,5)==self.session.target,'Temporary endpoint readback differs.')
        self.record['endpoint_redirected']=True;self.persist();await self.ble_logout()

    async def transfer(self):
        if self.cached:return
        await self.state(0)
        counts=await self.session.request(4664,22)
        require(len(counts)==16 and struct.unpack('<4I',counts)[3]>0,'No safe operator PIN attempt remains.')
        self.authenticated=True;self.logout_attempted=False
        try:
            await self.session.request(4664,4,struct.pack('<H',int(self.pin)),secret=True)
            require(await self.session.request(4664,0) in (b'\1',b'\3'),'Operator login refused; no PIN retry.')
            self.record['operator_verified']=True;self.persist()
            await self.session.request(5296,8)
            for _ in range(24):
                if await asyncio.to_thread(self.server.finished.wait,5):break
                await self.session.request(5296,6)
            require(self.server.finished.is_set() and not self.server.error,'The one-shot Wi-Fi file transfer did not finish.')
        finally:
            try:self.capture_terminal_transfer()
            finally:await self.ble_logout()

    def capture_terminal_transfer(self):
        # finished is set only after the owned server has completed report and
        # error updates. A timeout alone is not a terminal transfer receipt.
        if self.server and self.server.finished.is_set():
            self.record.update(lan=deepcopy(self.server.report),lan_terminal=True)
            if self.server.error:self.record['lan_error']=self.server.error
            self.persist()

    def failure_report(self):
        return self.record.get('lan') if self.record.get('lan_terminal') is True else None

    async def stop_listener(self):
        if self.server:self.server.stop.set()
        if self.thread:
            await asyncio.to_thread(self.thread.join,55)
            require(not self.thread.is_alive(),'The bounded LAN listener did not stop.')
        self.capture_terminal_transfer()
        self.record['listener_stopped']=True

    async def stop_firewall(self):
        if not self.firewall_process:
            self.record['firewall_removed']=True;return
        (self.firewall_run/'stop-firewall').touch()
        for _ in range(20):
            path=self.firewall_run/'firewall-state.json'
            if path.exists():
                try:state=json.loads(path.read_text(encoding='utf-8-sig'))
                except (OSError,ValueError):await asyncio.sleep(.5);continue
                if state.get('phase')=='removed' and not state.get('cleanupError'):
                    self.record['firewall_removed']=True;return
            await asyncio.sleep(.5)
        raise RuntimeError('Temporary firewall removal is unverified; inspect this job.')

    async def restore_endpoint(self):
        if self.cached:return
        require(not self.restore_attempted,'Endpoint restoration cannot be replayed.')
        self.restore_attempted=True;self.record['endpoint_restore_attempted']=True;self.persist()
        await self.stop_listener();await self.authenticate()
        endpoint=await self.session.service(5296,5)
        require(endpoint in (ORIGINAL,self.session.target),'Unexpected third-party endpoint; preserve it for inspection.')
        if endpoint!=ORIGINAL:await self.session.service(5296,4,ORIGINAL)
        require(await self.session.service(5296,5)==ORIGINAL,'Vendor endpoint restoration is unverified.')
        self.record['endpoint_restored']=True;self.persist();await self.ble_logout()

    async def sources(self):
        await self.state(0);await self.authenticate()
        require(await self.session.service(5296,5)==ORIGINAL,'Vendor endpoint changed before independent file readback.')
        await self.kernel.verify_files(self.session,self.spec['files'],self.record)
        await self.ble_logout();self.persist()

    async def image(self):
        await self.state(0)
        await self.kernel.fingerprint_image(self.session,self.before,self.record,'after_blocks',self.persist)
        await self.state(0)

    async def logout(self):
        require(await self.session.service(4664,0)==b'\0','Final Bluetooth logout is unverified.')
        self.record['final_login_level']='00';self.persist()
        if self.remember_pin and self.record.get('operator_verified'):
            try:
                OwnerPinVault(PRIVATE/'credentials/mower-pins').save({'mower':{'id':self.job['mower_id'],
                    'serial_number':self.job['serial_number']}},self.pin)
                self.record['pin_saved']=True
            except Exception:self.record['pin_saved']=False

    async def close(self):
        if self.closed:return
        self.closed=True
        try:
            if self.record.get('endpoint_change_attempted') and not self.restore_attempted:
                try:await self.restore_endpoint()
                except Exception as error:self.record['endpoint_cleanup_error']=type(error).__name__
        finally:
            errors=[]
            for action in (self.stop_listener,self.stop_firewall,self.disconnect):
                try:await action()
                except Exception as error:errors.append(type(error).__name__)
            self.pin=None;self.persist()
            require(not errors,'Delivery connection or firewall cleanup remains unverified.')

    def result(self):
        self.record['status']='FIXED_SIGNED_FILES_VERIFIED_NO_INSTALL';self.persist();return self.record


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute',action='store_true');parser.add_argument('--job');parser.add_argument('--source-sha256')
    args=parser.parse_args(argv)
    if not args.execute:
        host.preparation();checks.local_packages()
        print('OFFLINE_WIFI_DELIVERY_SOURCES_VERIFIED_NO_HARDWARE_ACCESS');return 0
    request_id(args.job)
    require(args.source_sha256==sha256(Path(__file__).read_bytes()).hexdigest(),'Delivery worker source changed after handoff.')
    raw=sys.stdin.readline(1025);require(len(raw)<=1024,'Invalid private delivery handoff.')
    document=json.loads(raw);del raw
    require(isinstance(document,dict) and set(document)=={'lease','pin','remember_pin'}
        and isinstance(document['lease'],str) and 32<=len(document['lease'])<=128
        and type(document['remember_pin']) is bool,'Expected one private delivery lease and optional PIN on stdin.')
    if document['pin'] is not None:validate_pin(document['pin'])
    jobs=FirmwareJobs(Store(PRIVATE/'observations.sqlite3'))
    def factory(job):return WifiDeliveryDriver(job,document['pin'],document['remember_pin'])
    try:result=asyncio.run(execute_job(jobs,args.job,document['lease'],factory,PRIVATE/'native-activity.lock'))
    finally:document['pin']=None
    print(json.dumps({'job_id':result['id'],'status':result['status']}));return 0 if result['status']=='verified' else 1


if __name__=='__main__':raise SystemExit(main())
