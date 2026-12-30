"""Resolve a logger connection timeout after an acknowledged restart.

No owner login, transfer, staging or restart. Preserve the failed transaction.
Only the original installer's unclaimed retirement is eligible, once.
"""
import argparse
import asyncio
import json
from pathlib import Path

import app_pull_worker as w
from app.server.collector_plan import verified_readback
from app.server.firmware_jobs import utc
from app.server.commands import request_id
from record_json import save


def pending(jobs, job_id, item, profile):
    request_id(job_id)
    job=jobs.get(job_id)
    with jobs.store.connect() as db:
        active=db.execute("SELECT id FROM firmware_jobs WHERE status IN ('reserved','running','uncertain')").fetchall()
    w.require(active==[(job_id,)] and job['serial_number']==profile.serial and job['mower_id']==profile.mower_id
              and job['status']=='uncertain' and job['phase']=='image' and job['worker_attempts']==1
              and job['execution_protocol']=='survey-pull-owner-v1' and job['last_error']=='worker_stopped'
              and tuple(job['steps'])==w.spec.PHASES[:-1]
              and all(step['attempts']==1 and step['status']==('claimed' if k=='image' else 'completed')
                      for k,step in job['steps'].items()),'Only an unresolved observation can continue.')
    folder=w.host.package.PRIVATE/'execution'/job_id
    record=json.loads((folder/'result.json').read_bytes())
    w.spec.activation_proof(job,record)
    stage=json.loads((folder/'signed-stage-claim.json').read_bytes())
    cycle=json.loads((folder/'cycle-claim.json').read_bytes())
    w.require(record['status']=='OWNER_LOGGING_ACTIVATION_ACKNOWLEDGED_OBSERVATION_PENDING'
              and record['release_sha256']==item['release_sha256']
              and record['stage_request_prepared'] and record['cycle_request_prepared']
              and stage['name']==item['name'] and stage['payload_sha256']==w.sha256(item['payload']).hexdigest()
              and cycle['operation']==list(w.install.owner.CYCLE) and cycle['argument_hex']=='03'
              and stage['replay_allowed'] is cycle['replay_allowed'] is False
              and not record.get('after_blocks') and not record.get('stable_versions')
              and not record['retirement_may_have_been_sent'] and not (folder/'retirement-claim.json').exists(),
              'A later operation might already have occurred.')
    return job,folder,record


async def inspect(job_id, folder):
    folder.mkdir(parents=True,exist_ok=False)
    read=dict(job_id=job_id,status='OWNER_NETWORK_STATUS_PENDING',started_at=w.install.now(),
              hardware_contacted=False,pin_requests=0,ack_requests=0,firmware_requests=0,
              settings_requests=0,motion_requests=0,encryption_added=False)
    try:
        await asyncio.wait_for(w.host.host.read(folder,read),240)
    except Exception as error:
        read.update(status='OWNER_NETWORK_STATUS_READ_STOPPED_NO_REPLAY',error_type=type(error).__name__)
        raise
    finally:
        read['finished_at']=w.install.now()
        save(folder/'result.json',read)


def transition(jobs,job,guard,record,*,finish=False):
    w.require(guard.fd is not None and guard.path.resolve()==(jobs.store.path.parent/'native-activity.lock').resolve(),
              'The observation must hold the native lease.')
    with jobs.store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        current=jobs._row(db,job['id'])
        w.require(current['status']=='uncertain' and current['revision']==job['revision']+int(finish)
                  and current['phase']==('retire' if finish else 'image'),'Observation journal changed.')
        step=current['steps'][current['phase']]
        w.require(step['status']=='claimed' and step['attempts']==1,'Invalid one-shot step.')
        now=utc().isoformat()
        if finish:
            result=w.spec.proof(current,record)
            current.update(status='verified',last_error=None,**result)
            current.pop('lease_sha256',None)
        else:
            w.spec.identity(record['post_transport'],job['serial_number'])
            w.install.owner.admit(record['after'],0)
            w.require(record['exact_image_and_stable_minute_verified'] and len(record['stable_versions'])==12
                      and w.fingerprint(record['after_blocks'])==w.spec.SPEC['after_blocks'],'Incomplete image observation.')
            current['steps']['retire']=dict(status='claimed',claimed_at=now,attempts=1)
            current.update(phase='retire',observation_sha256=record['inspection_sha256'])
        step.update(status='completed',completed_at=now)
        jobs._save(db,current)


async def resolve(jobs,job_id,action):
    with w.NativeFileMutex(w.PRIVATE/'native-activity.lock') as guard:
        item,profile=w.checked_pair()
        job,folder,record=pending(jobs,job_id,item,profile)
        receipt=w.host.package.PRIVATE/'reads'/job_id
        if action=='inspect':
            await inspect(job_id,receipt)
        read=json.loads((receipt/'result.json').read_bytes())
        verified_readback(read,item['after'],profile.serial)
        w.require(read['job_id']==job_id and read['started_at']>record['finished_at'],'Unexpected inspection.')
        w.host.admit(read['before'],0)
        if action!='finish':
            return 'INDEPENDENT_READBACK_VERIFIED'
        run=folder/'observation'
        run.mkdir(exist_ok=False)
        record.update(inspection_sha256=w.fingerprint(read),initial_result_sha256=w.fingerprint(record),
                      observation_started_at=w.install.now())
        claimed=False
        def persist(path,data):
            nonlocal claimed
            save(path,data)
            if data['retirement_may_have_been_sent'] and not claimed:
                transition(jobs,job,guard,data)
                claimed=True
        original=w.install.save
        try:
            w.install.save=persist
            await asyncio.wait_for(w.install.observe(run,record,item),240)
        finally:
            w.install.save=original
            record['observation_finished_at']=w.install.now()
            save(run/'result.json',record)
        w.require(claimed,'No retirement claim.')
        transition(jobs,job,guard,record,finish=True)
        return 'IMAGE_STABILITY_AND_RETIREMENT_VERIFIED'


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=('inspect','check','finish'))
    parser.add_argument('job')
    args=parser.parse_args()
    print(asyncio.run(resolve(w.FirmwareJobs(w.Store(w.PRIVATE/'observations.sqlite3')),args.job,args.action)))
