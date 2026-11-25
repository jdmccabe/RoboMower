"""Independent post-boot Pico readback after a passive wireless worker trial.

No erase, programming, MCU halt, reset or boot-flag operation. Only known debug
settings are restored after an exact complete running-image comparison.
"""
import argparse
from datetime import datetime,timezone
import json
from pathlib import Path
import shutil
import subprocess
import first_write_host as probe
import ram_worker_package as package
import passive_wireless_worker as passive

ROOT,PRIVATE=package.ROOT,package.PRIVATE

def admitted_trial(path):
    path=path.resolve(strict=True)
    package.require(path.is_relative_to(PRIVATE.resolve()),'Private trial required')
    record=json.loads((path/'result.json').read_text())
    package.require(record['mode'] in ('diagnostic','restore') and record['probe_mode']=='passive-powered'
        and record['usb_probe_absent'] is True,'Passive powered trial required')
    if record['status']=='STOPPED_PASSIVE_WORKER_KEEP_MOWER_POWER_NO_RETRY':
        passive.reviewed_retirement(path,record)
    else:
        package.require(record['status']=='PASSIVE_WORKER_BOOT_STABLE_STAGE_CLEAR_ACKNOWLEDGED_IMAGE_READBACK_PENDING'
            and record.get('stage_retirement_acknowledged') is True and record.get('final_login_level')=='00',
            'Completed passive activation, stable boot and stage-clear acknowledgement required')
    spec=package.bundle(record['mode'])
    package.require((path/'expected-after.bin').read_bytes()==spec['target'],'Prepared target differs')
    package.require(not (path/'image-readback-result.json').exists(),'Preserve existing image verification')
    return record,spec

SCRIPT='''source [find 440iq_spi_header_capture.tcl]
fw_identity
if {[fw_word 0xE000ED08]!=0x08020000 || ([fw_word 0xE000EDF0]&0x20000)!=0} {error "Normal running application required"}
if {([fw_word 0x40023C0C]&0x10000)!=0 || ([fw_word 0x40023C10]&0x80000000)==0} {error "Flash must be idle and locked"}
echo "PASSIVE_VERIFY_RUNNING_APP_FLASH_IDLE_LOCKED"
adapter speed 500
fw_new_dump [file join $verify_run full-flash.bin] 0x08000000 0x200000
if {![fw_same [file join $verify_run full-flash.bin] [file join $verify_run expected.bin] 0x200000]} {error "Complete running image differs"}
echo "PASSIVE_VERIFY_FULL_IMAGE_EXACT"
foreach {address value} {0xE000EDFC 0x01000000 0xE0042008 0x1000 0xE0042004 0} {
 mower.cpu write_memory $address 32 [list $value]
 if {[fw_word $address]!=$value} {error "Normal debug restoration differs"}
}
adapter speed 100
if {[fw_word 0xE000ED08]!=0x08020000 || ([fw_word 0xE000EDF0]&0x20000)!=0} {error "App no longer running"}
echo "PASSIVE_VERIFY_IMAGE_AND_NORMAL_DEBUG_COMPLETE"
shutdown
'''

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--trial',type=Path);parser.add_argument('--execute',action='store_true');parser.add_argument('--owner-ready',action='store_true')
    args=parser.parse_args(argv);passive.preparation()
    if not args.execute:print('OFFLINE_PASSIVE_IMAGE_VERIFIER_PREPARED_NO_USB_ACCESS');return 0
    package.require(args.owner_ready and args.trial is not None,'Fresh owner readiness and explicit completed trial required')
    trial=args.trial.resolve(strict=True);previous,spec=admitted_trial(trial);inventory=probe.probe_inventory()
    run=PRIVATE/('passive-image-readback-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'));run.mkdir()
    (run/'expected.bin').write_bytes(spec['target']);(run/'readback.tcl').write_text(SCRIPT)
    record={'status':'PREPARED_POSTBOOT_READ_ONLY_IMAGE_CHECK','trial':str(trial),'usb_inventory':inventory}
    print('RUN_DIRECTORY='+str(run),flush=True)
    command=[str(probe.EXE),'-s',str(probe.TOOL/'openocd/scripts'),'-s',str(ROOT),'-f',str(probe.CFG),
             '-c','init; set verify_run '+probe.tcl_path(run),'-f',str(run/'readback.tcl')]
    with (run/'openocd.log').open('wb') as out:
        result=subprocess.run(command,cwd=ROOT,stdout=out,stderr=subprocess.STDOUT)
    record['native_exit_code']=result.returncode
    try:
        package.require(result.returncode==0,'Readback stopped; inspect without reset/retry')
        package.require((run/'openocd.log').read_text(errors='replace').splitlines().count('PASSIVE_VERIFY_IMAGE_AND_NORMAL_DEBUG_COMPLETE')==1,
                        'Complete image/debug cleanup marker missing')
        image=(run/'full-flash.bin').read_bytes()
        package.require(len(image)==0x200000 and package.sha(image)==spec['after_sha'],'Complete image hash differs')
        record.update(status='PASSIVE_'+spec['mode'].upper()+'_COMPLETE_IMAGE_VERIFIED',sha256=spec['after_sha'])
        shutil.copyfile(run/'full-flash.bin',trial/'verified-postboot-flash.bin')
        (trial/'image-readback-result.json').write_text(json.dumps(record,indent=2))
        code=0
    except Exception as error:
        record.update(status='STOPPED_POSTBOOT_IMAGE_CHECK_NO_RESET_OR_WRITE',error=type(error).__name__+': '+str(error));code=1
    (run/'result.json').write_text(json.dumps(record,indent=2));print(record['status'],flush=True);return code

if __name__=='__main__':raise SystemExit(main())
