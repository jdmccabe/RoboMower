"""Durable ownership and one-use phase claims for the fixed installation pair."""
from datetime import datetime,timedelta,timezone
from hashlib import sha256
import hmac
import ipaddress
import json
import re
import secrets

from .commands import request_id
from .firmware_preflight import SCHEMA_SHA256,contract
from .map_locations import VERSION,serial_number,timestamp
from .public_reports import require
from .validation import fingerprint
from .native_lease import NativeFileMutex
from .transfer_diagnostics import public_transfer_diagnostics
from . import logger_install

PHASES=('preflight','sources','stage','restart','startup','image','retire','logout')
PHASE_PROTOCOL='fixed-phases-before-work-v1'
DELIVERY_PHASES=('preflight','listener','redirect','transfer','restore_endpoint','sources','image','logout')
DELIVERY_PROTOCOL='fixed-wifi-delivery-phases-v1'
ACTIVE=('reserved','running','uncertain')
ERRORS={'preflight_failed','source_verification_failed','connection_lost','worker_stopped','invalid_result','launch_failed'}
PUBLIC_FIELDS={'id','mower_id','serial_number','mode','contract_sha256','expected_before_sha256','expected_after_sha256',
    'preflight_sha256','created_at','review_expires_at','status','revision','worker_attempts','worker_pid','phase','steps',
    'last_error','worker_bound_at','result_sha256','verified_image_sha256','execution_protocol','closed_at',
    'operation','network','delivery','transfer_diagnostics'}


def phases(job):
    if job.get('operation')=='logger':return logger_install.PHASES
    require(job.get('operation','install') in ('install','wifi_delivery'),'Unknown firmware operation.')
    return DELIVERY_PHASES if job.get('operation')=='wifi_delivery' else PHASES


def phase_protocol(job):
    if job.get('operation')=='logger':return 'survey-pull-owner-v1'
    return DELIVERY_PROTOCOL if job.get('operation')=='wifi_delivery' else PHASE_PROTOCOL


def lan_network(network):
    require(isinstance(network,dict) and set(network)=={'bind','client_ip','port'},'Enter only the PC address, mower address and TCP port.')
    private=tuple(ipaddress.ip_network(value) for value in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16'))
    for key in ('bind','client_ip'):
        require(isinstance(network[key],str),'Canonical private IPv4 addresses are required.')
        value=ipaddress.ip_address(network[key])
        require(value.version==4 and str(value)==network[key] and any(value in subnet for subnet in private),
            'Use canonical private IPv4 addresses on your LAN.')
    require(network['bind']!=network['client_ip'] and type(network['port']) is int and 1024<=network['port']<=65535,
        'Use different PC and mower addresses and an unprivileged TCP port.')
    return dict(network)


def can_close_before_activation(job):
    steps=job.get('steps') or {};prefix=tuple(steps)
    return (job.get('operation','install')=='install' and job.get('status') in ('running','uncertain') and job.get('execution_protocol')==PHASE_PROTOCOL
        and type(job.get('worker_pid')) is int and job['worker_pid']>0
        and prefix in ((),('preflight',),('preflight','sources'))
        and job.get('phase')==(prefix[-1] if prefix else None)
        and all(isinstance(step,dict) and type(step.get('attempts')) is int and step['attempts']==1
            and step.get('status') in ('claimed','completed') for step in steps.values())
        and all(steps[key]['status']=='completed' for key in prefix[:-1]))


def utc(now=None):return now or datetime.now(timezone.utc)


def current_contract(job):
    if job.get('operation')=='logger':return logger_install.check_job(job)
    require(job.get('mode') in ('diagnostic','restore'),'Unknown fixed package mode.')
    phases(job)
    declared=contract();spec=declared['packages'][job['mode']]
    if job.get('operation')=='wifi_delivery':
        lan_network(job.get('network'))
        require(job.get('expected_before_sha256') in {image['sha256'] for image in declared['images'].values()}
            and job.get('expected_after_sha256')==job['expected_before_sha256'],'Delivery must preserve one known complete image.')
    else:require(job.get('expected_before_sha256')==spec['before_sha256']
        and job.get('expected_after_sha256')==spec['after_sha256'],'The reviewed package contract changed. Prepare a new review.')
    require(job.get('contract_sha256')==SCHEMA_SHA256,'The reviewed package contract changed. Prepare a new review.')
    return declared,spec


def validate_delivery(job,result):
    declared,spec=current_contract(job)
    require(isinstance(result,dict) and result.get('job_id')==job['id'] and result.get('mode')==job['mode']
        and result.get('operation')=='wifi_delivery' and result.get('status')=='FIXED_SIGNED_FILES_VERIFIED_NO_INSTALL',
        'The worker did not finish this exact package delivery.')
    identity=result.get('identity') or {}
    require(result.get('identity_verified') is True and isinstance(identity,dict) and type(identity.get('serial_number')) is int
        and identity['serial_number']==job['serial_number'] and identity.get('version')==VERSION,'Delivery mower identity differs.')
    digest=job['expected_before_sha256'];image=next(row for row in declared['images'].values() if row['sha256']==digest)
    require(result.get('expected_before_sha256')==digest and result.get('expected_after_sha256')==digest,'Delivery changed its image contract.')
    for field in ('before_blocks','after_blocks'):
        blocks=result.get(field)
        require(isinstance(blocks,list) and len(blocks)==128,'Delivery requires complete unchanged-image proof.')
        for row,expected in zip(blocks,image['blocks']):
            require(isinstance(row,dict) and type(row.get('offset')) is int and row['offset']==expected['offset']
                and row.get('sha256')==expected['sha256'],'Delivery image fingerprint differs.')
    files=result.get('file_readbacks')
    require(isinstance(files,list) and len(files)==2 and all(isinstance(row,dict) and isinstance(row.get('name'),str) for row in files)
        and {row.get('name') for row in files}==set(spec['files']),'Both independently read signed files are required.')
    for row in files:
        expected=spec['files'][row['name']]
        require(type(row.get('bytes')) is int and row['bytes']==expected['bytes'] and row.get('sha256')==expected['sha256'],
            'An independently read signed file differs.')
    for key in ('endpoint_restored','endpoint_original_verified','firewall_removed','listener_stopped'):
        require(result.get(key) is True,'Endpoint, listener or firewall cleanup is unverified.')
    require(result.get('final_login_level')=='00' and result.get('installer_staged') is False
        and result.get('reset_requested') is False and type(result.get('firmware_program_requests')) is int
        and result['firmware_program_requests']==0,'Delivery must not install or restart firmware, and must log out.')
    delivery=result.get('delivery');require(delivery in ('wifi_uploaded','already_cached'),'Unknown delivery result.')
    for key in ('operator_pin_requests_sent','update_connection_requests_sent'):
        require(type(result.get(key)) is int and result[key]==(1 if delivery=='wifi_uploaded' else 0),
            'The one-shot Wi-Fi trigger differs from the delivery outcome.')
    lan=result.get('lan')
    if delivery=='already_cached':require(lan is None,'Cached verification cannot claim a Wi-Fi transfer.')
    else:
        require(isinstance(lan,dict) and lan.get('status')=='SIGNED_FILES_UPLOADED_INDEPENDENT_BLE_READBACK_PENDING'
            and lan.get('expected_mower_identity_matched') is True and lan.get('lan_signature_sent_once') is True
            and type(lan.get('lan_login_level_verified')) is int and lan['lan_login_level_verified']==2
            and type(lan.get('lan_login_after_logout')) is int and lan['lan_login_after_logout']==0
            and lan.get('retained_files')==list(spec['files']),'Authenticated LAN transfer and logout are unverified.')
        rows=lan.get('files');require(isinstance(rows,list) and len(rows)==2,'Complete LAN write evidence is required.')
        require(all(isinstance(row,dict) and isinstance(row.get('name'),str) for row in rows)
            and {row['name'] for row in rows}==set(spec['files']),'LAN file names differ.')
        for row in rows:
            expected=spec['files'][row['name']]
            require(type(row.get('bytes')) is int and row['bytes']==expected['bytes'] and row.get('sha256')==expected['sha256'],
                'LAN write bytes differ from the fixed signed package.')
            require(row.get('closed') is True and type(row.get('written')) is int and row['written']==expected['bytes'],
                'Both LAN writes must be complete and acknowledged closed.')
    return {'result_sha256':fingerprint(result),'verified_image_sha256':digest,'delivery':delivery}


def validate_result(job,result):
    """Independent whole-image/source/activation check; worker success text is insufficient."""
    if job.get('operation')=='logger':return logger_install.proof(job,result)
    if job.get('operation')=='wifi_delivery':return validate_delivery(job,result)
    declared,spec=current_contract(job)
    require(isinstance(result,dict) and result.get('job_id')==job['id'] and result.get('mode')==job['mode']
        and result.get('status')=='SIGNED_WORKER_TARGET_WIRELESSLY_VERIFIED_OWN_STAGE_RETIRED',
        'The worker did not finish this exact firmware job.')
    identity=result.get('identity') or {}
    require(result.get('identity_verified') is True and isinstance(identity,dict)
        and type(identity.get('serial_number')) is int and identity['serial_number']==job['serial_number']
        and identity.get('version')==VERSION,'The worker identity differs from the reviewed mower.')
    require(result.get('expected_before_sha256')==spec['before_sha256'] and result.get('expected_after_sha256')==spec['after_sha256'],
        'The worker image pair differs.')
    for field,digest in (('before_blocks',spec['before_sha256']),('after_blocks',spec['after_sha256'])):
        image=next(row for row in declared['images'].values() if row['sha256']==digest);blocks=result.get(field)
        require(isinstance(blocks,list) and len(blocks)==128,'Complete pre/post image fingerprints are required.')
        for row,expected in zip(blocks,image['blocks']):
            require(isinstance(row,dict) and type(row.get('offset')) is int and row['offset']==expected['offset']
                and row.get('sha256')==expected['sha256'],'A firmware fingerprint differs.')
    files=result.get('file_readbacks')
    require(isinstance(files,list) and len(files)==2 and all(isinstance(row,dict) and isinstance(row.get('name'),str) for row in files)
        and {row.get('name') for row in files}==set(spec['files']),'Both exact signed source readbacks are required.')
    for row in files:
        expected=spec['files'][row['name']]
        require(type(row.get('bytes')) is int and row['bytes']==expected['bytes'] and row.get('sha256')==expected['sha256'],
            'A signed source readback differs.')
    for key in ('stage_acknowledged','restart_frame_transmitted','stage_retirement_acknowledged','startup_accepted'):
        require(result.get(key) is True,'Firmware activation, startup and own-stage retirement must all be verified.')
    for key in ('stage_rpc_result','stage_reply_bytes','retirement_rpc_result','retirement_reply_bytes','operator_pin_requests_sent'):
        require(type(result.get(key)) is int and result[key]==0,'Unexpected acknowledgement or PIN request.')
    require(result.get('final_login_level')=='00','Final logout is unverified.')
    startup=result.get('startup_classification') or {}
    require(isinstance(startup,dict) and startup.get('kind') in ('SINGLE_MAIN_START','AUTO_CONFIG_THREE_SECOND_POWER_CYCLE')
        and type(result.get('stable_version_checks')) is int and result['stable_version_checks']>=12,
        'A recognized startup and stable version window are required.')
    return {'result_sha256':fingerprint(result),'verified_image_sha256':spec['after_sha256']}


class FirmwareJobs:
    def __init__(self,store):self.store=store

    @staticmethod
    def _row(db,job_id):
        row=db.execute('SELECT status,revision,payload FROM firmware_jobs WHERE id=?',(job_id,)).fetchone()
        require(row is not None,'Firmware job not found.')
        job=json.loads(row[2])
        require(job.get('id')==job_id and job.get('status')==row[0] and job.get('revision')==row[1],
            'The firmware job journal differs from its indexed state.')
        require(job.get('status') in ('review','reserved','running','verified','not_activated','uncertain')
            and type(job.get('revision')) is int and job['revision']>=0 and isinstance(job.get('steps'),dict)
            and len(job['steps'])<=len(phases(job)) and all(key in phases(job) for key in job['steps']),
            'The firmware job state is invalid.')
        return job

    @staticmethod
    def _public(job):return {**{key:value for key,value in job.items() if key in PUBLIC_FIELDS},
        'can_close_before_activation':can_close_before_activation(job)}

    @staticmethod
    def _save(db,job):
        job['revision']+=1
        db.execute('UPDATE firmware_jobs SET status=?,revision=?,payload=? WHERE id=?',
            (job['status'],job['revision'],json.dumps(job),job['id']))

    @staticmethod
    def _lease(job,lease):
        require(isinstance(lease,str) and len(lease)<=128 and hmac.compare_digest(
            job.get('lease_sha256',''),sha256(lease.encode()).hexdigest()),'This process does not own the firmware job.')

    def get(self,job_id):
        request_id(job_id)
        with self.store.connect() as db:return self._public(self._row(db,job_id))

    def list(self,mower_id,limit=20):
        require(type(limit) is int and 1<=limit<=100,'Invalid firmware history limit.')
        with self.store.connect() as db:
            rows=db.execute("SELECT id FROM firmware_jobs WHERE mower_id=? ORDER BY "
                "CASE WHEN status IN ('reserved','running','uncertain') THEN 0 ELSE 1 END,rowid DESC LIMIT ?",
                (mower_id,limit)).fetchall()
            return [self._public(self._row(db,row[0])) for row in rows]

    def busy(self):
        with self.store.connect() as db:return self.store.active_firmware_job_in(db) is not None

    def review(self,snapshot,nonce,mode,preflight,now=None,*,operation='install',network=None):
        request_id(nonce);require(mode in ('diagnostic','restore'),'Choose the fixed diagnostic or exact restore.')
        require(operation in ('install','wifi_delivery'),'Choose installation or fixed package delivery.')
        mower=snapshot['mower'];serial=serial_number(mower.get('serial_number'));declared=contract();spec=declared['packages'][mode]
        require(serial is not None and isinstance(preflight,dict),'A verified account mower and preflight are required.')
        data={'id':nonce,'mower_id':mower['id'],'serial_number':serial,'mode':mode,'contract_sha256':SCHEMA_SHA256,
            'expected_before_sha256':spec['before_sha256'],'expected_after_sha256':spec['after_sha256'],
            'preflight_sha256':(preflight.get('capture') or {}).get('sha256')}
        if operation=='wifi_delivery':
            data.update(operation=operation,network=lan_network(network))
            data['expected_before_sha256']=(preflight.get('image') or {}).get('sha256')
            data['expected_after_sha256']=data['expected_before_sha256']
        else:require(network is None,'Installation does not use a Wi-Fi redirect.')
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute('SELECT 1 FROM firmware_jobs WHERE id=?',(nonce,)).fetchone():
                old=self._row(db,nonce)
                require(all(old.get(key)==value for key,value in data.items()),'This request ID belongs to a different firmware review.')
                return self._public(old)
            at=utc(now);capture=preflight.get('capture') or {}
            start,finish=timestamp(capture.get('started_at')),timestamp(capture.get('finished_at'))
            require(preflight.get('status')=='ready' and preflight.get('mower_id')==mower['id']
                and preflight.get('main_version')==VERSION and preflight.get('freshness')=='recent'
                and preflight.get('compatibility')=='matched' and start<=finish<=at and 0<=(at-start).total_seconds()<=90,
                'Read a fresh matching firmware preflight before reviewing an installation.')
            image=preflight.get('image') or {};gates=preflight.get('gates')
            expected_image=next((name for name,item in declared['images'].items() if item['sha256']==data['expected_before_sha256']),None)
            require(expected_image is not None and image.get('sha256')==data['expected_before_sha256'] and image.get('matched')==expected_image
                and image.get('status')=='matched' and type(image.get('blocks_checked')) is int and image['blocks_checked']==128
                and isinstance(gates,list) and len(gates)==13 and all(isinstance(row,dict) for row in gates),
                'The selected package does not match the complete checked image and conditions.')
            for row,method in zip(gates,declared['methods']):
                gate=method['gate'];kind=bool if method['outputs'][0][1]=='bool' else int
                require(row.get('id')==gate['id'] and row.get('passed') is True and row.get('rechecked') is True,
                    'The full preflight condition list differs.')
                for field in ('before_value','value'):
                    value=row.get(field)
                    require(type(value) is kind and (value==gate['equals'] if 'equals' in gate else gate['minimum']<=value<=gate['maximum']),
                        'The typed preflight condition does not pass.')
            require(isinstance(data['preflight_sha256'],str) and re.fullmatch('[0-9a-f]{64}',data['preflight_sha256']),
                'Invalid preflight fingerprint.')
            job={**data,'created_at':at.isoformat(),'review_expires_at':(at+timedelta(minutes=15)).isoformat(),
                'status':'review','revision':0,'worker_attempts':0,'worker_pid':None,'phase':None,'steps':{},'last_error':None}
            db.execute('INSERT INTO firmware_jobs(id,mower_id,status,revision,created_at,payload) VALUES(?,?,?,?,?,?)',
                (nonce,mower['id'],'review',0,job['created_at'],json.dumps(job)))
            return self._public(job)

    def reserve(self,job_id,revision,*,safe_space,pico_detached,keep_stopped,now=None):
        require(safe_space is True and pico_detached is True and keep_stopped is True,'Confirm the reviewed stopped, safe-space, detached-Pico setup.')
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE');job=self._row(db,job_id)
            if job['status']!='review':return {'claimed':False,'lease':None,'job':self._public(job)}
            require(type(revision) is int and revision==job['revision'],'The firmware review changed.')
            current_contract(job)
            require(timestamp(job['created_at'])<=utc(now)<=timestamp(job['review_expires_at']),
                'The firmware review expired or its clock differs; prepare a new review.')
            require(not self.store.active_firmware_job_in(db),'Another firmware job is active or unresolved.')
            pending=db.execute("SELECT 1 FROM commands WHERE mower_id=? AND json_extract(payload,'$.status') IN ('preparing','submitting') LIMIT 1",
                (job['mower_id'],)).fetchone()
            require(pending is None,'A mower command is still being submitted.')
            lease=secrets.token_urlsafe(32)
            job.update(status='reserved',worker_attempts=1,lease_sha256=sha256(lease.encode()).hexdigest())
            self._save(db,job);return {'claimed':True,'lease':lease,'job':self._public(job)}

    def bind_worker(self,job_id,lease,pid,now=None,*,protocol=None):
        require(type(pid) is int and pid>0,'A real worker process ID is required.')
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE');job=self._row(db,job_id);self._lease(job,lease)
            current_contract(job)
            require(protocol in (None,phase_protocol(job)),'Unknown firmware phase protocol for this operation.')
            require(job['status']=='reserved' and job['worker_pid'] is None,'The job cannot start another worker.')
            job.update(status='running',worker_pid=pid,worker_bound_at=utc(now).isoformat())
            if protocol is not None:job['execution_protocol']=protocol
            self._save(db,job)
            return self._public(job)

    def claim_phase(self,job_id,lease,phase):
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE');job=self._row(db,job_id);self._lease(job,lease)
            if phase in job['steps']:return {'claimed':False,'job':self._public(job)}
            current_contract(job)
            sequence=phases(job);require(phase in sequence,'Unknown firmware phase.')
            require(job['status']=='running' and len(job['steps'])<len(sequence),'The firmware worker is not running.')
            require(phase==sequence[len(job['steps'])] and all(step['status']=='completed' for step in job['steps'].values()),
                'Finish the preceding firmware phase before claiming another.')
            job['steps'][phase]={'status':'claimed','attempts':1,'claimed_at':utc().isoformat()}
            job['phase']=phase;self._save(db,job)
            return {'claimed':True,'job':self._public(job)}

    def complete_phase(self,job_id,lease,phase):
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE');job=self._row(db,job_id);self._lease(job,lease)
            require(phase in phases(job),'Unknown firmware phase.')
            require(job['status']=='running' and phase in job['steps'],'The firmware phase was not claimed.')
            step=job['steps'][phase]
            if step['status']=='completed':return self._public(job)
            require(job['phase']==phase and step['status']=='claimed','The firmware phase changed.')
            step.update(status='completed',completed_at=utc().isoformat());self._save(db,job)
            return self._public(job)

    def logger_progress(self,job_id,lease,written,checked):
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE');job=self._row(db,job_id);self._lease(job,lease)
            logger_install.check_job(job)
            step=job['steps'].get('sources',{})
            require(job['status']=='running' and job['phase']=='sources' and step.get('status')=='claimed'
                and type(written) is int and step.get('written',0)<=written<=logger_install.write_limit()
                and type(checked) is int and step.get('checked',0)<=checked<=532992,
                'Unexpected logger transfer progress.')
            step.update(written=written,checked=checked)
            self._save(db,job)

    def fail(self,job_id,lease,code,transfer_report=None):
        require(isinstance(code,str) and code in ERRORS,'Use a fixed firmware failure reason.')
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE');job=self._row(db,job_id);self._lease(job,lease)
            if job['status'] in ('verified','not_activated','uncertain'):return self._public(job)
            require(job['status'] in ('reserved','running'),'The firmware job has not started.')
            uncertain=('redirect' in job['steps']) if job.get('operation')=='wifi_delivery' else ('stage' in job['steps'])
            job.update(status='uncertain' if uncertain else 'not_activated',last_error=code)
            if job.get('operation')=='wifi_delivery':
                details=public_transfer_diagnostics(transfer_report)
                if details is not None:job['transfer_diagnostics']=details
            self._save(db,job);return self._public(job)

    def cancel_unstarted(self,job_id,revision):
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE');job=self._row(db,job_id)
            require(type(revision) is int and revision==job['revision'],'The firmware job changed.')
            require(job['status'] in ('review','reserved') and job['worker_pid'] is None and not job['steps'],
                'A started or uncertain firmware job cannot be cancelled as unstarted.')
            job.update(status='not_activated',last_error='launch_cancelled');job.pop('lease_sha256',None)
            self._save(db,job);return self._public(job)

    def close_before_activation(self,job_id,revision,guard):
        request_id(job_id)
        require(isinstance(guard,NativeFileMutex) and guard.fd is not None
            and guard.path.resolve()==(self.store.path.parent/'native-activity.lock').resolve(),
            'Closing a started job requires the free native file lease.')
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE');job=self._row(db,job_id)
            if job['status']=='not_activated' and job.get('last_error')=='closed_before_activation':return self._public(job)
            require(type(revision) is int and job['revision']==revision,'The firmware job changed. Reload it before closing.')
            current_contract(job)
            require(can_close_before_activation(job),'Only a qualified worker with no activation claim can be closed.')
            at=utc().isoformat()
            db.execute("UPDATE firmware_inspections SET status='failed',payload=json_set(payload,'$.status','failed',"
                "'$.error','read_interrupted','$.finished_at',?) WHERE job_id=? AND status='claimed'",(at,job_id))
            job.update(status='not_activated',last_error='closed_before_activation',closed_at=at);job.pop('lease_sha256',None)
            self._save(db,job);return self._public(job)

    def finish(self,job_id,lease,result):
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE');job=self._row(db,job_id);self._lease(job,lease)
            proof=validate_result(job,result)
            if job['status']=='verified':
                require(job.get('result_sha256')==proof['result_sha256'],'The accepted firmware result differs.')
                return self._public(job)
            require(job['status']=='running' and tuple(job['steps'])==phases(job)
                and all(step['status']=='completed' for step in job['steps'].values()),
                'All bounded firmware phases must complete before accepting the independent proof.')
            job.update(status='verified',**proof);self._save(db,job);return self._public(job)
