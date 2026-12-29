"""Fixed logger job for the PC firmware journal. Review is local and never logs in."""
import argparse
import asyncio
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
import pull_logger_host as host
import owner_retained_pair_transfer as retained
from record_json import save
from app.server import logger_install as spec
from app.server.collector_http import load_plan
from app.server.firmware_jobs import FirmwareJobs, phase_protocol
from app.server.native_lease import NativeFileMutex
from app.server.store import Store
from app.server.validation import fingerprint

PRIVATE = ROOT.parent/'app/private'
install = host.install
require = host.package.require


def package_files(files, *, verify_only=False):
    require(fingerprint({k:sha256(v).hexdigest() for k,v in files.items()})==spec.FILES,
            'The exact four signed logger files are required.')
    return retained.RetainedPairFiles(files,spec.RETAINED,verify_only=verify_only)


def checked_pair():
    install.audit()
    item=host.release.bundle('diagnostic')
    profile,image,_=load_plan(PRIVATE/'onboard')
    require(profile.serial==install.owner.SERIAL and item['before']==image
            and item['before_sha256']==spec.SPEC['before_sha256']
            and item['after_sha256']==spec.SPEC['after_sha256']
            and host.release.bundle('restore')['after']==image, 'Logger or receiver identity differs.')
    package_files(item['files'])
    return item,profile


def review(jobs,path):
    item,profile=checked_pair()
    require(path.resolve().parent.parent==(host.package.PRIVATE/'execution').resolve()
            and path.name=='result.json','Use a private installer preflight.')
    record=json.loads(path.read_bytes())
    spec.identity(record['transport'],profile.serial)
    now=datetime.now(timezone.utc)
    require(record['status']=='OWNER_LOGGING_PUBLIC_PREFLIGHT_VERIFIED_NOT_SENT'
            and record['mode']=='diagnostic' and record['link_close_verified']
            and not record['pin_submitted_once'] and not record['stage_may_have_been_sent']
            and not record['cycle_may_have_been_sent'] and not record['transfer']['requests']
            and record['release_sha256']==item['release_sha256']
            and record['before_sha256']==item['before_sha256'] and record['after_sha256']==item['after_sha256']
            and fingerprint(record['before_blocks'])==spec.BEFORE
            and now-timedelta(seconds=90)<=datetime.fromisoformat(record['started_at'])
            <=datetime.fromisoformat(record['finished_at'])<=now,'Fresh matching public preflight required.')
    for state in ('before','fresh_before_login'):
        host.admit(record[state],0)
    job=dict(id=str(uuid4()),operation='logger',mode='diagnostic',mower_id=profile.mower_id,
             serial_number=profile.serial,contract_sha256=fingerprint(spec.SPEC),
             expected_before_sha256=item['before_sha256'],expected_after_sha256=item['after_sha256'],
             preflight_sha256=fingerprint(record),created_at=now.isoformat(),
             review_expires_at=(now+timedelta(minutes=15)).isoformat(),status='review',revision=0,
             worker_attempts=0,worker_pid=None,phase=None,steps={},last_error=None)
    spec.check_job(job)
    with jobs.store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        require(not jobs.store.active_firmware_job_in(db),'An earlier operation is unresolved.')
        require(not db.execute("SELECT 1 FROM firmware_jobs WHERE json_extract(payload,'$.preflight_sha256')=?",
                               (job['preflight_sha256'],)).fetchone(),'Preflight already reviewed.')
        db.execute('INSERT INTO firmware_jobs(id,mower_id,status,revision,created_at,payload) VALUES(?,?,?,?,?,?)',
                   (job['id'],profile.mower_id,'review',0,job['created_at'],json.dumps(job)))
    return job['id']


class Progress:
    """Mirror the sealed installer's before-send checkpoints to the app lease."""
    def __init__(self,jobs,job_id,lease):
        self.jobs,self.job_id,self.lease=jobs,job_id,lease
        self.phase=None
        self.advance('preflight')

    def advance(self,phase):
        if self.phase==phase:
            return
        if self.phase:
            self.jobs.complete_phase(self.job_id,self.lease,self.phase)
        require(self.jobs.claim_phase(self.job_id,self.lease,phase)['claimed'],'Phase was already claimed.')
        self.phase=phase

    def persist(self,path,record):
        save(path,record)
        if record.get('retirement_may_have_been_sent'):
            self.advance('retire')
        elif record.get('cycle_acknowledged'):
            self.advance('image')
        elif record.get('cycle_may_have_been_sent'):
            self.advance('restart')
        elif record.get('stage_may_have_been_sent'):
            self.advance('stage')
        elif record.get('phase')=='fixed_package_transfer':
            self.advance('sources')
            rows=record.get('transfer',{}).get('files',[])
            if rows:
                self.jobs.logger_progress(self.job_id,self.lease,sum(r['written_bytes'] for r in rows),
                                          sum(r['readback_bytes'] for r in rows))


async def execute(jobs,job_id,lease,pin):
    with NativeFileMutex(PRIVATE/'native-activity.lock'):
        pending=jobs.get(job_id)
        spec.check_job(pending)
        job=jobs.bind_worker(job_id,lease,os.getpid(),protocol=phase_protocol(pending))
        progress=Progress(jobs,job_id,lease)
        try:
            item,profile=checked_pair()
            require(profile.mower_id==job['mower_id'] and profile.serial==job['serial_number'],
                    'Wrong owner mower.')
            run=host.package.PRIVATE/'execution'/job_id
            run.mkdir(exist_ok=False)
            record=dict(job_id=job_id,status='OWNER_LOGGING_INSTALL_PENDING',phase='native_lease',
                        mode='diagnostic',started_at=install.now(),before_sha256=item['before_sha256'],
                        after_sha256=item['after_sha256'],release_sha256=item['release_sha256'],
                        motion_requests=0,settings_requests=0,stage_may_have_been_sent=False,
                        cycle_may_have_been_sent=False,retirement_may_have_been_sent=False)
            # Local isolated module in this one-shot worker. Preserve every
            # native before-send claim, acknowledgement and cleanup check.
            install.FixedPackageFiles,install.transfer,install.save=package_files,retained.transfer,progress.persist
            try:
                await asyncio.wait_for(install.capture(run,record,item,install.owner.parse_pin(pin)),1500)
                pin=None
                require(record.get('cycle_acknowledged') is True,'Restart was not acknowledged.')
                await asyncio.wait_for(install.observe(run,record,item),240)
                install.owner.admit(record['after'],0)
            finally:
                record['finished_at']=install.now()
                save(run/'result.json',record)
            jobs.complete_phase(job_id,lease,'retire')
            return jobs.finish(job_id,lease,record)
        except Exception as error:
            print('Stopped',progress.phase,type(error).__name__)
            return jobs.fail(job_id,lease,{'preflight':'preflight_failed','sources':'source_verification_failed'}
                             .get(progress.phase,'worker_stopped'))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument('--review',type=Path)
    mode.add_argument('--execute',action='store_true')
    parser.add_argument('--job')
    parser.add_argument('--source-sha256')
    args=parser.parse_args()
    if not args.review and not args.execute:
        checked_pair()
        print('Verified logger pair offline')
        return 0
    jobs=FirmwareJobs(Store(PRIVATE/'observations.sqlite3'))
    if args.review:
        print('Review ready',review(jobs,args.review))
        return 0
    require(args.source_sha256==sha256(Path(__file__).read_bytes()).hexdigest(),'Worker changed.')
    doc=json.loads(sys.stdin.readline(1025))
    require(set(doc)=={'lease','pin'},'Invalid worker handoff.')
    result=asyncio.run(execute(jobs,args.job,doc.pop('lease'),doc.pop('pin')))
    print(result['status'])
    return int(result['status']!='verified')


if __name__=='__main__':
    raise SystemExit(main())
