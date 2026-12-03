"""One owner installation followed by one independent read and local plan activation.

Uses the unchanged qualified 5AF update/restore and normal one-use owner PIN.
No command replay, automatic firmware retry, key change or motion command.
Offline by default. The PC service reload is a separate local step.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import native_log_reconnect_host as h
from record_json import save

BATCH=h.package.PRIVATE/'batch-20261203'
SOURCES=('native_log_batch.py','test_native_log_batch.py',
    '../app/server/collector_run_quality.py','../app/server/collector_runs.py','../app/server/test_collector_run_quality.py',
    '../app/src/NativeRunQuality.tsx','../app/src/CollectorDeliveryDiagnostics.tsx',
    '../app/src/TelemetryHistory.tsx','../app/src/telemetryChart.ts','../app/src/SavedCollectorPanel.tsx',
    '../app/scripts/logging-batch-browser-smoke.js','owner_package_cache.py','test_owner_package_cache.py','test_native_log_cached_pipeline.py')
PROOFS=('batch-tests.txt','quality-tests.txt','ui-build.txt','ui-render.txt','cache-tests.txt','cached-pipeline-tests.txt')
SUCCESS='OWNER_LOGGING_IMAGE_VERIFIED_SCREEN_AND_FIELD_CHECKS_PENDING'


def verify_batch():
    h.release.verify_release()
    record=json.loads((BATCH/'qualification.json').read_bytes())
    h.package.require(record['status']=='BATCH_OFFLINE_QUALIFIED_NOT_INSTALLED' and record['hardware_contacted'] is False
        and record['target_sha256']==h.package.TARGET_SHA
        and record['release_sha256']==h.release.digest(h.release.release.RELEASE),'Exact qualified batch required.')
    h.package.require(record['source_sha256']=={n:h.package.digest(h.package.ROOT/n) for n in SOURCES},'Batch source changed.')
    h.package.require(set(record['proof_sha256'])==set(PROOFS),'Complete batch proof required.')
    for name in PROOFS:
        h.package.require(h.package.digest(BATCH/name)==record['proof_sha256'][name],'Batch proof changed: '+name)
    return record


def installed(record):
    image=h.package.assets('diagnostic')['after']
    h.package.require(record['status']==SUCCESS and record['mode']=='diagnostic'
        and record['before_sha256']==h.package.INSTALL_BEFORE_SHA and record['after_sha256']==h.package.TARGET_SHA
        and record['release_sha256']==h.release.digest(h.release.release.RELEASE)
        and record['source_sha256']==h.package.digest(__file__),'Exact successful batch installation required.')
    h.package.require(all(record.get(k) is True for k in ('stage_acknowledged','cycle_acknowledged',
        'retirement_acknowledged','exact_image_and_stable_minute_verified','post_link_close_verified')),
        'Installation, stability, retirement and closure must all be confirmed.')
    h.package.require(record.get('motion_requests')==0 and record.get('settings_requests')==0
        and record.get('encryption_added') is False and len(record.get('stable_versions',[]))==12,'Unchanged owner policy required.')
    expected=[dict(offset=i,sha256=sha256(image[i:i+0x4000]).hexdigest()) for i in range(0,0x200000,0x4000)]
    h.package.require(record.get('after_blocks')==expected,'Every installed block must match.')
    transport=record.get('post_transport') or {}
    raw=bytes.fromhex(transport.get('close_link_response',''))
    channel=transport.get('channel')
    h.package.require(type(channel) is int and 0<channel<0x80000000,'A valid Main link is required.')
    h.package.require(h.install.valid_frame(raw) and raw[4:8]==bytes(4) and raw[8]==0 and len(raw)==18 and raw[10:-2]==b'\3\1'+channel.to_bytes(4,'little'),
        'Positive post-install link closure required.')
    return image


def finish(run, *, read_once=None, activate=None):
    """Claim once before reading; any uncertain boundary stops without replay."""
    run=Path(run).resolve(strict=True)
    h.package.require(run.is_relative_to((h.package.PRIVATE/'execution').resolve()),'Private existing installation required.')
    image=installed(json.loads((run/'result.json').read_bytes()))
    read=h.package.PRIVATE/'reads'/('batch-'+run.name)
    h.package.require(not read.exists(),'Preserve the prior independent read; no automatic retry.')
    h.install.claim(run,'batch-handoff-claim.json',dict(read=str(read),source_sha256=h.package.digest(__file__),replay_allowed=False))
    receipt=dict(status='BATCH_INDEPENDENT_READ_PENDING',install_result_sha256=h.package.digest(run/'result.json'),
        read=str(read),hardware_contacted=False,pin_requests=0,firmware_requests=0,settings_requests=0,motion_requests=0,encryption_added=False)
    save(run/'batch-handoff.json',receipt)
    try:
        receipt['hardware_contacted']=True
        code=(read_once or h.host.read_once)(read)
        h.package.require(code==0,'Independent read stopped; do not reinstall or retry automatically.')
        proof=json.loads((read/'result.json').read_bytes())
        if activate is None:
            sys.path.insert(0,str(h.package.ROOT.parent))
            from app.server.collector_plan import activate
        receipt['activation']=activate(h.package.ROOT.parent/'app/private/onboard',image,proof,h.package.INSTALL_BEFORE_SHA)
        receipt['readback_sha256']=h.package.digest(read/'result.json')
        receipt['status']='BATCH_IMAGE_AND_PLAN_VERIFIED_PC_SERVICE_RELOAD_PENDING'
    except Exception as error:
        receipt.update(status='BATCH_HANDOFF_STOPPED_REVIEW_REQUIRED_NO_REPLAY',error_type=type(error).__name__)
    save(run/'batch-handoff.json',receipt)
    return receipt


def execute_form(pin):
    try:
        document,run=h.update.target(h.update.RUN)
        command=[str(h.install.ROOT/'tools/ble-venv/Scripts/python.exe'),'-B',__file__,'--execute',
                 '--mode',document['mode'],'--run',str(run)]
        process=subprocess.Popen(command,stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
            text=True,cwd=h.install.ROOT.parent,creationflags=subprocess.CREATE_NO_WINDOW)
        process.stdin.write(pin+'\n');process.stdin.close();pin=None
        code=process.wait(timeout=2100)
        result=json.loads((run/'result.json').read_bytes())
        path=run/'batch-handoff.json'
        status=json.loads(path.read_bytes())['status'] if path.exists() else result['status']
        h.update.form.STATE.update(phase='helper_exited',helperExitCode=code,status=status,report=str(run/'result.json'))
    except Exception as error:
        h.update.form.STATE.update(phase='launcher_review_required',errorType=type(error).__name__)
    finally:
        pin=None;h.update.form.save_state()


def configure():
    import owner_package_cache as cached
    h.install.FixedPackageFiles=cached.CachedPackageFiles
    h.install.transfer=cached.transfer
    # The form pins this complete wrapper, not an earlier helper path.
    h.host.__file__=h.install.__file__=h.update.__file__=__file__
    h.host.execute_form=execute_form


def main():
    if len(sys.argv)==1 or '--check' in sys.argv:
        verify_batch();print('BATCH_OFFLINE_QUALIFIED_NOT_INSTALLED');return 0
    verify_batch();configure()
    if '--prepare-form' in sys.argv or '--serve-form' in sys.argv:
        p=argparse.ArgumentParser(description=__doc__)
        p.add_argument('--prepare-form',action='store_true');p.add_argument('--serve-form',action='store_true')
        p.add_argument('--mode',choices=['diagnostic'],default='diagnostic');p.add_argument('--run',type=Path,required=True);a=p.parse_args()
        if a.prepare_form:
            h.update.prepare(a.run,a.mode);print('BATCH_FORM_PREPARED_NOT_OPENED')
        else:
            import native_log_reconnect_form_keepalive as keeper
            keeper.serve(a.run.resolve(strict=True))
        return 0
    if '--finish-handoff' in sys.argv:
        p=argparse.ArgumentParser();p.add_argument('--finish-handoff',action='store_true');p.add_argument('--run',required=True,type=Path);a=p.parse_args()
        receipt=finish(a.run);print(receipt['status']);return int('STOPPED' in receipt['status'])
    code=h.install.main()
    if code==0 and '--execute' in sys.argv:
        run=Path(sys.argv[sys.argv.index('--run')+1])
        result=json.loads((run/'result.json').read_bytes())
        if result['mode']=='diagnostic':
            receipt=finish(run);print(receipt['status']);return int('STOPPED' in receipt['status'])
    return code

if __name__=='__main__':raise SystemExit(main())
