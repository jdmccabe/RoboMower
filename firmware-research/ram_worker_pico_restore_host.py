"""Prepared emergency Pico restore for e596 baseline; offline by default.

Never called automatically after a worker error. No process timeout, retry or
automatic recovery after erase. A successful restore still requires retirement
of any staged worker before normal field use.
"""
import argparse
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import subprocess
import first_write_host as proven
import owner_auth_host as owner

ROOT=Path(__file__).resolve().parent
PRIVATE=ROOT/'private/owner-updater-20261024'
ARTIFACTS=PRIVATE/'flash-worker-preparation-20261025T040148660063Z/pico-restore-artifacts'
SOURCES=('ram_worker_pico_restore_host.py','ram_worker_pico_restore.tcl',
         'test_ram_worker_pico_restore_host.py','test_ram_worker_pico_restore.tcl')

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def validate_preparation():
    owner.validate_preparation()
    data=(ARTIFACTS/'baseline-full.bin').read_bytes()
    if len(data)!=0x200000 or hashlib.sha256(data).hexdigest()!=owner.CANDIDATE_SHA:
        raise ValueError('Exact current owner-auth baseline required')
    for sector,offset in ((6,0x40000),(23,0x1E0000)):
        if (ARTIFACTS/f'baseline-sector-{sector:02d}.bin').read_bytes()!=data[offset:offset+0x20000]:
            raise ValueError('Baseline recovery sector differs')
    plan=json.loads((PRIVATE/'current-baseline-recovery-plan.json').read_text())
    if set(plan['sources'])!=set(SOURCES):raise ValueError('Complete recovery source seal required')
    for name,expected in plan['sources'].items():
        if sha(ROOT/name)!=expected:raise ValueError('Prepared recovery source changed: '+name)
    for name,expected in plan['proofs'].items():
        if sha(PRIVATE/name)!=expected:raise ValueError('Recovery proof changed: '+name)
    return plan

def command(run):
    return [str(proven.EXE),'-s',str(proven.TOOL/'openocd/scripts'),'-s',str(ROOT),
        '-f',str(proven.CFG),'-f',str(ROOT/'ram_worker_pico_restore.tcl'),'-c',
        f'init; mower_ram_worker_restore {proven.tcl_path(ARTIFACTS)} {proven.tcl_path(run)}; shutdown']

def verify(run,log):
    for marker in ('RAM_RECOVERY_COMPLETE_BASELINE_EXACT_BEFORE_BOOT',
                   'RAM_RECOVERY_NORMAL_APP_AND_POST_BOOT_BASELINE_VERIFIED',
                   'RAM_RECOVERY_COMPLETE_RETIRE_STAGED_WORKER_BEFORE_FIELD_USE'):
        if log.splitlines().count(marker)!=1:raise ValueError('Recovery completion marker missing')
    if 'RAM_RECOVERY_STOPPED_KEEP_POWER_AND_PICO_CONNECTED' in log:raise ValueError('Recovery stopped')
    for name in ('restored-before-boot.bin','restored-after-boot.bin'):
        if sha(run/name)!=owner.CANDIDATE_SHA:raise ValueError('Restored full image differs')

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute',action='store_true');parser.add_argument('--owner-ready',action='store_true')
    args=parser.parse_args(argv);plan=validate_preparation()
    if not args.execute:print('OFFLINE_CURRENT_BASELINE_RECOVERY_VERIFIED_NO_USB_OR_MOWER_ACCESS');return 0
    if not args.owner_ready:raise ValueError('Fresh owner physical readiness required')
    inventory=proven.probe_inventory();validate_preparation()
    run=PRIVATE/('pico-ram-worker-recovery-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'));run.mkdir()
    record={'status':'PREPARED_EXPLICIT_EMERGENCY_RESTORE','preparation':plan,'usb_inventory':inventory,'stage_retirement_pending':True}
    def save():(run/'result.json').write_text(json.dumps(record,indent=2))
    save();print('RUN_DIRECTORY='+str(run),flush=True)
    with (run/'openocd.log').open('wb') as out:
        proc=subprocess.Popen(command(run),cwd=ROOT,stdout=out,stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess,'CREATE_NEW_PROCESS_GROUP',0))
        record.update(status='RUNNING_KEEP_POWER_AND_PICO_CONNECTED',openocd_pid=proc.pid);save()
        code=proc.wait()
    record.update(native_exit_code=code,log_sha256=sha(run/'openocd.log'))
    try:
        if code:raise ValueError('Native recovery failed; inspect held state before any action')
        verify(run,(run/'openocd.log').read_text(errors='replace'))
        record.update(status='CURRENT_BASELINE_RESTORED_STAGE_RETIREMENT_PENDING',baseline_sha256=owner.CANDIDATE_SHA)
        save();print(record['status']);return 0
    except Exception as error:
        record.update(status='STOPPED_REVIEW_REQUIRED_KEEP_POWER_AND_PICO_CONNECTED',error=str(error))
        save();print(record['status']+': '+str(error));return 1

if __name__=='__main__':raise SystemExit(main())
