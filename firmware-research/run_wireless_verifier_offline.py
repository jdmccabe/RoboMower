"""Native Jim Tcl fault injection; no adapter, target configuration or init."""
from datetime import datetime,timezone
import hashlib
import itertools
import json
from pathlib import Path
import subprocess
import first_write_host as probe
import prepare_wireless_verifier as candidate

ROOT=candidate.ROOT
PRIVATE=ROOT/'private/wireless-image-verification-20261030'

def main():
    artifacts=PRIVATE/'artifacts';base=(artifacts/'original-full.bin').read_bytes();target=(artifacts/'candidate-full.bin').read_bytes()
    generated=PRIVATE/'controller-fixtures';generated.mkdir(exist_ok=True)
    fixtures={'short.bin':base[:-1],'bad-sector.bin':bytes(0x20000)}
    bad=bytearray(base);bad[0x20000]^=1;fixtures['outside-bad.bin']=bytes(bad)
    for first,second in itertools.product(('original','candidate','erased'),repeat=2):
        image=bytearray(base)
        for state,offset in ((first,0x1a0000),(second,0x1e0000)):
            image[offset:offset+0x20000]=b'\xff'*0x20000 if state=='erased' else (base if state=='original' else target)[offset:offset+0x20000]
        fixtures[f'original-original-{first}-{second}.bin']=bytes(image)
    for name,data in fixtures.items():
        path=generated/name
        if path.exists():
            if path.read_bytes()!=data:raise ValueError('Preserve changed fixture '+name)
        else:path.write_bytes(data)
    run=PRIVATE/('controller-offline-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'));run.mkdir()
    command=[str(probe.EXE),'-s',str(ROOT),'-c','noinit','-c',
        'set owner_test_root '+probe.tcl_path(PRIVATE)+'; set owner_run_root '+probe.tcl_path(run),
        '-f',str(ROOT/'test_wireless_verifier_controller.tcl')]
    result=subprocess.run(command,capture_output=True,timeout=60);log=result.stdout+result.stderr
    (run/'openocd.log').write_bytes(log);text=log.decode(errors='replace')
    count=text.count('OFFLINE_WIRELESS_VERIFIER_CONTROLLER_PASS ')
    accepted=result.returncode==0 and count==24 and 'OFFLINE_WIRELESS_VERIFIER_CONTROLLER_TESTS_PASSED_24' in text
    record=dict(status='OFFLINE_CONTROLLER_24_CASES_PASSED' if accepted else 'OFFLINE_CONTROLLER_FAILED',
                native_exit_code=result.returncode,cases=count,hardware_access=False,log_sha256=hashlib.sha256(log).hexdigest())
    (run/'result.json').write_text(json.dumps(record,indent=2))
    print('RUN_DIRECTORY='+str(run));print(json.dumps(record))
    if not accepted:print(text[-2000:])
    return 0 if accepted else 1

if __name__=='__main__':raise SystemExit(main())
