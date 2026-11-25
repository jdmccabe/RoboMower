"""Read-only evidence for interrupted jobs; never releases firmware ownership."""
from datetime import datetime,timezone
from hashlib import sha256
import hmac
import json
import secrets
import os
from pathlib import Path
import subprocess
import threading

from .commands import request_id
from .firmware_jobs import FirmwareJobs,current_contract
from .firmware_preflight import validate,gate_passed,display_value,FirmwarePreflightCache
from .map_locations import timestamp,ROOT,NativeLocationBridge,LocationError
from .native_lease import NativeFileMutex
from .public_reports import require
from .validation import fingerprint

PUBLIC={'id','job_id','expected_revision','status','started_at','finished_at','summary','error'}


def utc(now=None):return now or datetime.now(timezone.utc)


class FirmwareInspections:
    def __init__(self,store):self.store=store

    def _guard(self,guard):
        require(isinstance(guard,NativeFileMutex) and guard.fd is not None
            and guard.path.resolve()==(self.store.path.parent/'native-activity.lock').resolve(),
            'Inspection requires the reader-owned native file lease.')

    @staticmethod
    def _row(db,nonce):
        row=db.execute('SELECT job_id,status,payload FROM firmware_inspections WHERE id=?',(nonce,)).fetchone()
        require(row is not None,'Firmware inspection not found.')
        record=json.loads(row[2])
        require(record.get('id')==nonce and record.get('job_id')==row[0] and record.get('status')==row[1]
            and record['status'] in ('claimed','captured','failed'),'The firmware inspection journal differs.')
        return record

    @staticmethod
    def _public(record):return {key:value for key,value in record.items() if key in PUBLIC}

    @staticmethod
    def _save(db,record):
        db.execute('UPDATE firmware_inspections SET status=?,payload=? WHERE id=?',
            (record['status'],json.dumps(record),record['id']))

    @staticmethod
    def _token(record,token):
        require(isinstance(token,str) and len(token)<=128 and hmac.compare_digest(
            record.get('token_sha256',''),sha256(token.encode()).hexdigest()),'This reader does not own the inspection.')

    def get(self,nonce):
        request_id(nonce)
        with self.store.connect() as db:return self._public(self._row(db,nonce))

    def view(self,job_id):
        request_id(job_id)
        with self.store.connect() as db:
            def latest(captured=False):
                row=db.execute("SELECT id FROM firmware_inspections WHERE job_id=? "+
                    ("AND status='captured' " if captured else '')+'ORDER BY rowid DESC LIMIT 1',(job_id,)).fetchone()
                return self._public(self._row(db,row[0])) if row else None
            return {'latest_attempt':latest(),'latest_capture':latest(True)}

    def begin(self,job_id,nonce,revision,guard,pid,now=None):
        self._guard(guard);request_id(job_id);request_id(nonce)
        require(type(revision) is int and revision>=0 and type(pid) is int and pid>0,'Invalid inspection handoff.')
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE');job=FirmwareJobs._row(db,job_id)
            old=db.execute('SELECT 1 FROM firmware_inspections WHERE id=?',(nonce,)).fetchone()
            if old:
                record=self._row(db,nonce)
                require(record['job_id']==job_id and record['expected_revision']==revision,'This inspection ID belongs to another request.')
                return {'claimed':False,'token':None,'inspection':self._public(record)}
            require(job['status'] in ('running','uncertain') and job['revision']==revision,
                'Only an unchanged started or unresolved firmware job can be inspected.')
            current_contract(job);at=utc(now).isoformat()
            # Acquiring the worker's OS lease excludes all work in the old
            # executor. A PID or an observation timeout is never enough.
            for row in db.execute("SELECT id FROM firmware_inspections WHERE job_id=? AND status='claimed'",(job_id,)).fetchall():
                interrupted=self._row(db,row[0]);interrupted.update(status='failed',finished_at=at,error='read_interrupted')
                self._save(db,interrupted)
            if job['status']=='running':job.update(status='uncertain',last_error='worker_stopped')
            FirmwareJobs._save(db,job)
            token=secrets.token_urlsafe(32)
            record={'id':nonce,'job_id':job_id,'expected_revision':revision,'status':'claimed','reader_pid':pid,
                'started_at':at,'finished_at':None,'summary':None,'error':None,'token_sha256':sha256(token.encode()).hexdigest()}
            db.execute('INSERT INTO firmware_inspections(id,job_id,status,payload) VALUES(?,?,?,?)',
                (nonce,job_id,'claimed',json.dumps(record)))
            return {'claimed':True,'token':token,'inspection':self._public(record)}

    def complete(self,nonce,token,capture,guard,now=None):
        self._guard(guard);request_id(nonce)
        require(len(json.dumps(capture).encode('utf-8'))<=FirmwarePreflightCache.byte_limit,
            'The inspection capture exceeds the preflight size limit.')
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE');record=self._row(db,nonce);self._token(record,token)
            require(record['status']=='claimed','This inspection attempt is already consumed.')
            job=FirmwareJobs._row(db,record['job_id']);_,spec=current_contract(job)
            require(job['status']=='uncertain','Firmware ownership changed during inspection.')
            declared,before,after,matched,_=validate(capture,job['serial_number'])
            start,finish=timestamp(capture['captured_at']),timestamp(capture['finished_at']);at=utc(now)
            require(timestamp(record['started_at'])<=start<=finish<=at,'The inspection capture is outside its claimed time window.')
            image=declared['images'].get(matched) or {};digest=image.get('sha256')
            relation='not_checked' if after is None else 'unrecognized' if not digest else 'before' if digest==spec['before_sha256'] else 'target'
            gates=[]
            for method in declared['methods']:
                gate=method['gate'];key=gate['id'];value=(after if after is not None else before)[key]
                gates.append({'id':key,'label':gate['label'],'value':value,'display':display_value(method,value),
                    'passed':gate_passed(method,before[key]) and (after is None or gate_passed(method,value)),'rechecked':after is not None})
            record.update(status='captured',finished_at=at.isoformat(),summary={
                'capture_sha256':fingerprint(capture),'captured_at':capture['captured_at'],'finished_at':capture['finished_at'],
                'image_relation':relation,'matched_image':matched,'image_sha256':digest,'blocks_checked':len(capture['blocks']),
                'main_version':declared['version'],'conditions_passed':after is not None and all(gate['passed'] for gate in gates),
                'conditions':gates,'installer_state':'unverified','job_released':False})
            self._save(db,record);return self._public(record)

    def fail(self,nonce,token,reason,guard,now=None):
        self._guard(guard);request_id(nonce)
        require(reason in ('read_failed','read_interrupted'),'Unknown inspection failure.')
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE');record=self._row(db,nonce);self._token(record,token)
            require(record['status']=='claimed','This inspection attempt is already consumed.')
            record.update(status='failed',finished_at=utc(now).isoformat(),error=reason);self._save(db,record)
            return self._public(record)


class NativeFirmwareInspectionBridge:
    """Only the inspection child bypasses the unresolved-job native gate."""
    def __init__(self,store,location_bridge,root=ROOT):
        self.store=store;self.root=Path(root);self.location=NativeLocationBridge(self.root)
        lock=getattr(location_bridge,'lock',None)
        self.lock=getattr(lock,'thread_lock',None) or lock or threading.Lock()
        self.script=self.root/'firmware-research/inspect_firmware_job.py'

    def configured(self,snapshot):
        return (self.store.path.resolve()==(self.root/'app/private/observations.sqlite3').resolve()
            and self.script.is_file() and self.location.configured(snapshot))

    def capture(self,snapshot,job,nonce):
        require(self.configured(snapshot),'The fixed job inspection reader is not configured on this PC.')
        request_id(nonce)
        if not self.lock.acquire(blocking=False):raise LocationError('A nearby operation is already active.')
        try:
            completed=subprocess.run([str(self.location.python),'-B',str(self.script),'--execute','--job',job['id'],
                '--request',nonce,'--expected-revision',str(job['revision']),'--source-sha256',sha256(self.script.read_bytes()).hexdigest()],
                cwd=self.script.parent,capture_output=True,text=True,encoding='utf-8',timeout=120,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
            result=json.loads(completed.stdout.strip().splitlines()[-1])
            require(completed.returncode in (0,1) and result.get('inspection_id')==nonce
                and result.get('status') in ('claimed','captured','failed'),'The job inspection reader did not return a bounded result.')
            return result
        except (subprocess.SubprocessError,OSError,ValueError,IndexError):
            raise LocationError('The read-only job inspection did not complete. The previous report was retained; no firmware action was requested.') from None
        finally:self.lock.release()
