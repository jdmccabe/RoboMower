"""Explicit Pico recovery to0ec500 after a matched worker failure.

Never invoked by an update automatically. The before-boot image is mandatory;
stable postboot fingerprints and own-stage retirement remain separate gates.
"""
import argparse
from datetime import datetime,timezone
import json
from pathlib import Path
import subprocess
import prepare_verified_workers as package
import wireless_verifier_host as verifier

ROOT,PRIVATE=package.ROOT,package.PRIVATE
ARTIFACTS=package.PACKAGES/'recovery'
PLAN=PRIVATE/'recovery-plan.json'
SOURCES=('verified_worker_recovery_host.py','verified_worker_recovery.tcl',
         'test_verified_worker_recovery.tcl','run_verified_worker_recovery_offline.py',
         'test_verified_worker_recovery_host.py','prepare_verified_workers.py',
         'ram_worker_pico_restore.tcl','440iq_owner_auth.tcl')

def validate_artifacts():
    image=(ARTIFACTS/'baseline-full.bin').read_bytes()
    package.require(len(image)==0x200000 and package.sha(image)==package.BASE_SHA,'Only complete0ec500 recovery allowed')
    for number,offset in ((6,0x40000),(23,0x1e0000)):
        package.require((ARTIFACTS/f'baseline-sector-{number:02d}.bin').read_bytes()==image[offset:offset+0x20000],
                        'Recovery fragment differs from baseline')
    return image

def preparation():
    package.admitted_baseline();validate_artifacts();plan=json.loads(PLAN.read_text())
    package.require(plan['status']=='MATCHED_0EC500_RECOVERY_OFFLINE_QUALIFIED'
        and set(plan['sources'])==set(SOURCES),'Complete explicit recovery source seal required')
    for name,digest in plan['sources'].items():package.require(package.sha((ROOT/name).read_bytes())==digest,'Recovery source changed '+name)
    for name,digest in plan['proofs'].items():package.require(package.sha((PRIVATE/name).read_bytes())==digest,'Recovery proof changed '+name)
    return plan

def command(run):
    return [str(verifier.probe.EXE),'-s',str(verifier.probe.TOOL/'openocd/scripts'),'-s',str(ROOT),
            '-f',str(verifier.probe.CFG),'-f',str(ROOT/'verified_worker_recovery.tcl'),'-c',
            'init; mower_ram_worker_restore '+verifier.probe.tcl_path(ARTIFACTS)+' '+verifier.probe.tcl_path(run)+'; shutdown']

def verify(run,log):
    expected=validate_artifacts();lines=log.splitlines()
    for marker in ('RAM_RECOVERY_COMPLETE_BASELINE_EXACT_BEFORE_BOOT',
                   'RAM_RECOVERY_INITIAL_APP_SEEN_POSTBOOT_IMAGE_PROOF_PENDING',
                   'RAM_RECOVERY_NATIVE_COMPLETE_POSTBOOT_AND_STAGE_CLEAR_PENDING'):
        package.require(lines.count(marker)==1,'Missing or repeated recovery marker '+marker)
    package.require('RAM_RECOVERY_STOPPED_KEEP_POWER_AND_PICO_CONNECTED' not in log,'Recovery stopped; preserve held state')
    package.require([x for x in lines if x.startswith('CONTROLLED_RESET ')]==['CONTROLLED_RESET 1 init','CONTROLLED_RESET 2 halt'],
                    'Unexpected recovery reset or retry')
    actual=(run/'restored-before-boot.bin').read_bytes()
    package.require(actual==expected,'Complete restored image differs')
    before=(run/'before.bin').read_bytes()
    package.require(len(before)==0x200000 and before[:0x40000]==expected[:0x40000]
        and before[0x60000:0x1e0000]==expected[0x60000:0x1e0000],'Preimage differs outside6/23')
    sequence=[]
    for number,offset in ((6,0x40000),(23,0x1e0000)):
        if before[offset:offset+0x20000]!=expected[offset:offset+0x20000]:
            sequence.append('RAM_RECOVERY_ERASE_PROGRAM_SECTOR_'+str(number))
            package.require((run/f'sector-{number:02d}.bin').read_bytes()==expected[offset:offset+0x20000],
                            'Restored sector differs')
    package.require([x for x in lines if x.startswith('RAM_RECOVERY_ERASE_PROGRAM_SECTOR_')]==sequence,'Unexpected recovery erase order/scope')
    return dict(baseline_sha256=package.BASE_SHA,before_sha256=package.sha(before),programmed_sectors=len(sequence),postboot_proof_pending=True,stage_retirement_pending=True)

def admit_trial(trial,now):
    trial=trial.resolve(strict=True)
    package.require(trial.is_relative_to(PRIVATE.resolve()),'Explicit matched-worker trial required')
    record=json.loads((trial/'result.json').read_text());spec=package.bundle(record['mode'],signed=True)
    package.require(record.get('stage_acknowledged') is True and record.get('stage_rpc_result')==0
        and record.get('stage_reply_bytes')==0 and record.get('expected_after_sha256')==spec['after_sha']
        and record.get('restart_transmission_begun') is True and record.get('staged_payload_name')==spec['name']
        and record.get('staged_payload_sha256')==package.sha(spec['payload']),
        'Owned acknowledged fixed worker stage required for recovery admission')
    verifier.admit_recovery_power(record,now)
    package.require(not (trial/'pico-recovery-attempt.json').exists(),'Prior explicit recovery attempt requires review; never replay')
    return record

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--execute',action='store_true')
    parser.add_argument('--owner-ready',action='store_true');parser.add_argument('--trial',type=Path)
    args=parser.parse_args(argv);plan=preparation()
    if not args.execute:print('OFFLINE_MATCHED_0EC500_RECOVERY_PREPARED_NO_HARDWARE_ACCESS');return 0
    package.require(args.owner_ready and args.trial is not None,'Owner readiness and explicit failed-worker trial required')
    trial=args.trial.resolve(strict=True);basis=admit_trial(trial,datetime.now(timezone.utc));inventory=verifier.probe.probe_inventory()
    run=PRIVATE/('explicit-recovery-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'));run.mkdir()
    with (trial/'pico-recovery-attempt.json').open('x') as out:json.dump(dict(run=str(run),scope='One explicit6/23 recovery attempt; never automatic or replayed'),out)
    record=dict(status='EXPLICIT_RECOVERY_NATIVE_PENDING_KEEP_POWER_AND_PICO_CONNECTED',preparation=plan,
        failed_trial=str(trial),usb_inventory=inventory,power_basis_utc=basis['power_measurement_utc'])
    package.save(run/'result.json',record);print('RUN_DIRECTORY='+str(run),flush=True)
    with (run/'openocd.log').open('wb') as out:
        native=subprocess.run(command(run),cwd=ROOT,stdout=out,stderr=subprocess.STDOUT)
    record.update(native_exit_code=native.returncode,native_log_sha256=package.sha((run/'openocd.log').read_bytes()))
    try:
        package.require(native.returncode==0,'Recovery stopped; inspect before any further reset or write')
        record['proof']=verify(run,(run/'openocd.log').read_text(errors='replace'))
        record['status']='BASELINE_BEFORE_BOOT_VERIFIED_POSTBOOT_AND_OWN_STAGE_CLEAR_PENDING';code=0
    except Exception as error:record.update(status='STOPPED_EXPLICIT_RECOVERY_NO_RETRY_KEEP_POWER',error=type(error).__name__+': '+str(error));code=1
    package.save(run/'result.json',record);print(record['status'],flush=True);return code

if __name__=='__main__':raise SystemExit(main())
