"""Internal app worker for the qualified fixed pair. Offline unless explicitly launched.

Only a reserved SQLite job and its stdin lease can execute. This adapter reuses
the sealed no-keypad protocol and signed bytes; it never uploads arbitrary files,
changes settings, requests mowing or resumes an earlier activation.
"""
import argparse
import asyncio
from datetime import datetime,timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import sys

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent))
from app.server.commands import request_id
from app.server.firmware_executor import execute_job
from app.server.firmware_jobs import FirmwareJobs,current_contract
from app.server.store import Store
import no_keypad_install as host
import capture_firmware_preflight as checks

require=host.require
PRIVATE=ROOT.parent/'app/private'


def now():return datetime.now(timezone.utc).isoformat()


def configuration(serial):
    path=PRIVATE/'ble-locations.json'
    require(path.stat().st_size<=16384,'Invalid private Bluetooth configuration size.')
    import re
    item=json.loads(path.read_text(encoding='utf-8'))['devices'][str(serial)]
    require(item.get('version')==checks.VERSION and isinstance(item.get('address'),str)
            and re.fullmatch(r'(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}',item['address']),
            'No exact mower Bluetooth configuration.')
    return item['address']


def verified_spec(job):
    declared,expected=current_contract(job)
    host.preparation();checks.local_packages()
    spec=host.package.bundle(job['mode'],signed=True)
    require(spec['before_sha']==expected['before_sha256'] and spec['after_sha']==expected['after_sha256']
            and spec['name']==expected['name'],'Fixed package differs from the reviewed job.')
    return declared,spec


class FixedFirmwareDriver:
    def __init__(self,job):
        request_id(job['id']);self.job=job
        self.declared,self.spec=verified_spec(job)
        address=configuration(job['serial_number'])
        # The accepted kernel additionally pins the serial/version at every link.
        require(address.upper()==host.accepted.ADDRESS.upper(),'Configured address differs from the qualified mower.')
        self.run=PRIVATE/'firmware-jobs'/job['id']
        self.run.mkdir(parents=True,exist_ok=False)
        self.record=dict(job_id=job['id'],mode=job['mode'],status='PREPARED_APP_FIXED_WORKER',
            expected_before_sha256=self.spec['before_sha'],expected_after_sha256=self.spec['after_sha'],
            probe_mode='detached',recovery_pico_present=False,recovery_pico_inventory=[],
            usb_pico_absent=False,pico_signal_leads_detached=True,owner_safe_space_confirmed=True,
            motor_isolation=False,operator_pin_requests_sent=0,restart_transmission_begun=False,
            worker_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
            scope='Fixed6/23 signed pair; fresh app claims, full image proofs, no PIN, motion command or automatic recovery.')
        self.client=self.session=None;self.authenticated=False;self.restarting=False;self.logout_attempted=False;self.image_verified=False
        self.kernel=host.make_kernel(self.record)
        self.kernel.PRIVATE=self.run.parent
        def claim(mode,probe_mode='detached'):
            require(mode==job['mode'] and probe_mode=='detached','Only this job owns its activation claim.')
            return self.run/'activation-attempt.json'
        self.kernel.claim=claim
        self.native_restart=self.kernel.send_restart_once
        async def deferred_restart(session,record,persist):
            require(record.get('stage_acknowledged') is True and not record.get('restart_transmission_begun'),
                    'Only an acknowledged stage can reach the separate restart phase.')
            record['restart_deferred_to_journal']=True;persist()
        self.kernel.send_restart_once=deferred_restart
        source=self.run/'source-snapshot';source.mkdir()
        for name in host.SOURCES:shutil.copy2(ROOT/name,source/name)
        shutil.copy2(Path(__file__),source/Path(__file__).name)
        self.persist()

    def persist(self):
        path=self.run/'result.json';pending=path.with_suffix('.tmp')
        with pending.open('w',encoding='utf-8',newline='\n') as out:
            json.dump(self.record,out,indent=2);out.write('\n');out.flush();os.fsync(out.fileno())
        pending.replace(path)

    async def connect(self):
        require(self.client is None,'An earlier connection is still open.')
        self.restarting=False;self.logout_attempted=False
        device=await self.kernel.BleakScanner.find_device_by_address(self.kernel.ADDRESS,timeout=8)
        require(device is not None,'Mower unavailable; no connection retry.')
        self.client=self.kernel.BleakClient(device,timeout=12,pair=False,
            winrt={'use_cached_services':False,'address_type':'public'})
        await self.client.__aenter__()
        self.session=await self.kernel.linked(self.client,self.spec,self.record)
        data=await host.access.getter(self.session,4698,10)
        require(len(data)==4 and int.from_bytes(data,'little')==self.job['serial_number'],
                'Connected mower serial differs from the reviewed job.')
        self.record.update(identity_verified=True,identity={'serial_number':int.from_bytes(data,'little'),'version':checks.VERSION})

    async def state(self,login):
        values=[]
        for method in self.declared['methods']:
            raw=await host.access.getter(self.session,*method['operation'])
            output=method['outputs'][0];gate=method['gate']
            require(len(raw)==output[2],'A native condition has an unexpected width.')
            value=int.from_bytes(raw,'little')
            if output[1]=='bool':require(value in (0,1),'Invalid native Boolean.');value=bool(value)
            expected=login if gate['id']=='login' else gate.get('equals')
            require(value==expected if expected is not None else gate['minimum']<=value<=gate['maximum'],
                    'A required firmware condition changed: '+gate['id'])
            values.append({'id':gate['id'],'value':value})
        self.record.setdefault('app_state_checks',[]).append({'at':now(),'conditions':values})
        self.record['battery_percent']=next(row['value'] for row in values if row['id']=='battery')
        self.record['power_measurement_utc']=now();self.persist()

    async def preflight(self):
        self.kernel.no_debugger();self.kernel.startup.pico_absent()
        self.record.update(no_active_debugger=True,usb_pico_absent=True);self.persist()
        await self.connect();await self.state(0)
        files=await self.kernel.startup.listing(self.session)
        self.kernel.save(self.run/'files-before.json',files)
        baseline=self.kernel.startup.last_log(files);require(baseline>=0,'Startup log baseline is missing.')
        self.record['baseline_log_sequence']=baseline
        await self.kernel.fingerprint_image(self.session,self.spec['before'],self.record,'before_blocks',self.persist)
        await self.state(0)

    async def authenticate(self):
        await self.session.authenticate_service(self.kernel.service_key(ROOT/'private/tif-decompiled/TifBase.Robotics.MowerInterface.G4/Security.cs'))
        self.authenticated=True
        require(await self.session.service(4664,0)==b'\2','Expected service role was not established.')

    async def sources(self):
        await self.authenticate()
        await self.kernel.verify_files(self.session,self.spec['files'],self.record)
        await self.kernel.preflight(self.session,self.record)
        await self.kernel.fresh_status(self.session,self.record)
        await self.state(2)

    async def stage(self):
        await self.kernel.fresh_status(self.session,self.record);await self.state(2)
        await self.kernel.activate_once(self.session,self.run,self.record,self.persist)
        require(self.record.get('stage_acknowledged') is True and self.record.get('restart_deferred_to_journal') is True
                and not self.record.get('restart_transmission_begun'),'Stage did not complete without a restart.')

    async def restart(self):
        require(self.record.get('stage_acknowledged') is True,'Stage acknowledgement is missing.')
        self.restarting=True
        await self.native_restart(self.session,self.record,self.persist)
        require(self.record.get('restart_frame_transmitted') is True,'Restart transmission is uncertain; never replay.')
        await self.disconnect(logout=False)

    async def startup(self):
        await self.kernel.startup.observe(self.run,self.record['baseline_log_sequence'],self.record,self.persist)
        classification=self.kernel.config_cycle.classify(self.run,self.record)
        self.record['startup_classification']=classification
        require(self.kernel.config_cycle.accepted(classification) and self.record.get('stable_version_checks',0)>=12,
                'Unexplained or unstable startup; preserve the owned stage.')
        self.record['startup_accepted']=True;self.persist()

    async def image(self):
        await self.connect();await self.state(0)
        await self.kernel.fingerprint_image(self.session,self.spec['target'],self.record,'after_blocks',self.persist)
        self.kernel.owned(self.run,self.record)
        self.image_verified=True

    async def retire(self):
        require(self.image_verified is True,'Complete target-image and owned-startup verification required before retirement.')
        await self.authenticate()
        with (self.run/'stage-retirement-attempt.json').open('x') as out:
            json.dump({'job_id':self.job['id'],'rpc':'4842/2','scope':'One owned-stage invalidation; never replay'},out)
        result,body=await self.session.clear_once()
        self.record.update(retirement_rpc_result=result,retirement_reply_bytes=len(body));self.persist()
        require(result==0 and not body,'Owned-stage retirement is uncertain; keep power.')
        self.record['stage_retirement_acknowledged']=True;self.persist()

    async def logout(self):
        require(not self.logout_attempted,'Logout was already attempted; no replay.')
        self.logout_attempted=True
        await self.session.service(4664,15)
        self.record['final_login_level']=(await self.session.service(4664,0)).hex();self.persist()
        require(self.record['final_login_level']=='00','Final logout is unverified.')
        self.authenticated=False

    async def disconnect(self,logout=True):
        if self.client is None:return
        try:
            if self.session is not None:
                if logout and self.authenticated and not self.restarting and not self.logout_attempted:
                    self.logout_attempted=True
                    try:
                        await self.session.service(4664,15)
                        self.record['cleanup_login_level']=(await self.session.service(4664,0)).hex()
                    except Exception as error:self.record['cleanup_logout_error']=type(error).__name__
                await self.kernel.startup.close(self.client,self.session,self.record)
        finally:
            client=self.client;self.client=self.session=None;self.authenticated=False
            await client.__aexit__(None,None,None);self.persist()

    async def close(self):await self.disconnect()

    def result(self):
        require(self.record.get('operator_pin_requests_sent')==0
                and not self.record.get('outgoing_rpc_counts',{}).get('4664/4'),'PIN-free execution was not preserved.')
        self.record.update(status='SIGNED_WORKER_TARGET_WIRELESSLY_VERIFIED_OWN_STAGE_RETIRED',
            full_image_verified_by_block_fingerprints=True,no_keypad_installation_verified=True)
        self.persist();return self.record


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute',action='store_true');parser.add_argument('--job');parser.add_argument('--source-sha256')
    args=parser.parse_args(argv)
    if not args.execute:
        host.preparation();checks.local_packages()
        print('OFFLINE_APP_FIXED_WORKER_VERIFIED_NO_HARDWARE_ACCESS');return 0
    request_id(args.job)
    require(args.source_sha256==sha256(Path(__file__).read_bytes()).hexdigest(),'Worker source changed after handoff.')
    raw=sys.stdin.readline(1025)
    require(len(raw)<=1024,'Invalid private worker handoff.')
    document=json.loads(raw)
    require(isinstance(document,dict) and set(document)=={'lease'} and isinstance(document['lease'],str)
            and 32<=len(document['lease'])<=128,'Expected one private job lease on stdin.')
    jobs=FirmwareJobs(Store(PRIVATE/'observations.sqlite3'))
    result=asyncio.run(execute_job(jobs,args.job,document['lease'],FixedFirmwareDriver,PRIVATE/'native-activity.lock'))
    print(json.dumps({'job_id':result['id'],'status':result['status']}))
    return 0 if result['status']=='verified' else 1


if __name__=='__main__':raise SystemExit(main())
