"""New-baseline recovery fault fixtures and native Jim Tcl; no USB or init."""
from datetime import datetime,timezone
import itertools
import json
import subprocess
import prepare_verified_workers as package
import wireless_verifier_host as verifier

def main():
    base=package.admitted_baseline();target=package.bundle('diagnostic')['target']
    run=package.PRIVATE/('recovery-offline-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'));run.mkdir()
    fixtures=run/'fixtures';fixtures.mkdir()
    for first,second in itertools.product(('original','candidate','erased'),repeat=2):
        data=bytearray(base)
        for state,offset in ((first,0x40000),(second,0x1e0000)):
            data[offset:offset+0x20000]=b'\xff'*0x20000 if state=='erased' else (base if state=='original' else target)[offset:offset+0x20000]
        (fixtures/f'{first}-{second}.bin').write_bytes(data)
    bad=bytearray(base);bad[0x1af610]^=1
    (fixtures/'outside-bad.bin').write_bytes(bad);(fixtures/'bad-sector.bin').write_bytes(bytes(0x20000))
    command=[str(verifier.probe.EXE),'-s',str(package.ROOT),'-c','noinit','-c',
        'set recovery_test_root '+verifier.probe.tcl_path(run)+'; set recovery_artifacts '+verifier.probe.tcl_path(package.PACKAGES/'recovery'),
        '-f',str(package.ROOT/'test_verified_worker_recovery.tcl')]
    native=subprocess.run(command,cwd=package.ROOT,capture_output=True,timeout=60)
    log=native.stdout+native.stderr;(run/'openocd.log').write_bytes(log);text=log.decode(errors='replace')
    count=text.count('OFFLINE_RAM_RECOVERY_PASS ');accepted=native.returncode==0 and count==15 and 'OFFLINE_RAM_RECOVERY_TESTS_PASSED_15' in text
    record=dict(status='MATCHED_RECOVERY_15_OFFLINE_CASES_PASSED' if accepted else 'MATCHED_RECOVERY_OFFLINE_FAILED',cases=count,
        native_exit_code=native.returncode,hardware_access=False,baseline_sha256=package.BASE_SHA,log_sha256=package.sha(log))
    package.save(run/'result.json',record);print('RUN_DIRECTORY='+str(run));print(json.dumps(record))
    if not accepted:print(text[-2000:])
    return 0 if accepted else 1

if __name__=='__main__':raise SystemExit(main())
