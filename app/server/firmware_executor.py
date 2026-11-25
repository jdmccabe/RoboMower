"""Run one reserved fixed firmware job; never resume, retry or recover implicitly."""
from .firmware_jobs import phases,phase_protocol
from .native_lease import NativeFileMutex
from .public_reports import require
import logging
import os


async def execute_job(jobs,job_id,lease,factory,lock_path):
    # The child owns this handle. A web-service exit cannot release its lease.
    with NativeFileMutex(lock_path):
        pending=jobs.get(job_id)
        job=jobs.bind_worker(job_id,lease,os.getpid(),protocol=phase_protocol(pending))
        driver=None;closed=False;phase='preflight'
        try:
            driver=factory(job)
            for phase in phases(job):
                claim=jobs.claim_phase(job_id,lease,phase)
                require(claim['claimed'] is True,'A consumed firmware phase cannot run again.')
                await getattr(driver,phase)()
                jobs.complete_phase(job_id,lease,phase)
            closed=True;await driver.close();phase='result'
            return jobs.finish(job_id,lease,driver.result())
        except BaseException as error:
            logging.getLogger(__name__).exception('Firmware worker stopped during %s',phase)
            if driver is not None and not closed:
                try:await driver.close()
                except BaseException:pass  # Preserve the original failure and durable claims.
            code={'preflight':'preflight_failed','sources':'source_verification_failed','result':'invalid_result'}.get(phase,'connection_lost')
            report=None
            if driver is not None:
                try:
                    reader=getattr(driver,'failure_report',None)
                    if callable(reader):report=reader()
                except Exception:pass  # Diagnostics cannot mask the original failed phase.
            failed=jobs.fail(job_id,lease,code,transfer_report=report)
            if not isinstance(error,Exception):raise
            return failed
