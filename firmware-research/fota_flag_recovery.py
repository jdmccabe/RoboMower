"""Matching fifteen-case recovery simulation. Never initializes a real probe."""
import argparse
import json
from pathlib import Path
from types import SimpleNamespace

import prepare_fota_flag_snapshot as patch
import prepare_fota_flag_workers as package
from paused_wifi_service_install import isolated

DIRECTORY=patch.PRIVATE/'recovery'


def fixture():
    reuse=isolated('collector_read_recovery.py','_fota_flags_mocked_recovery')
    reuse.patch=SimpleNamespace(BASELINE=patch.original.BASELINE,BASE_SHA=patch.original.BASE_SHA,build=patch.build)
    reuse.package,reuse.DIRECTORY=package,DIRECTORY
    return reuse


def prepare():
    result=fixture().prepare()
    for name in ('prepare_fota_flag_snapshot.py','prepare_fota_flag_workers.py','test_fota_flag_snapshot.py','test_fota_flag_workers.py','fota_flag_recovery.py'):
        result['sources'][name]=patch.original.digest((patch.ROOT/name).read_bytes())
    for path in (DIRECTORY/'fixtures').iterdir():result['generated'][path.relative_to(DIRECTORY).as_posix()]=patch.original.digest(path.read_bytes())
    candidate=patch.build(patch.original.BASELINE.read_bytes())
    assert (DIRECTORY/'fixtures/candidate-candidate.bin').read_bytes()==candidate
    result['candidate_sha256']=patch.original.digest(candidate)
    (DIRECTORY/'preparation.json').write_text(json.dumps(result,indent=2)+'\n')
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    group=parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--prepare',action='store_true');group.add_argument('--check',action='store_true')
    args=parser.parse_args()
    result=prepare() if args.prepare else fixture().check()
    print(json.dumps({'status':result['status'],'cases':result.get('cases'),'hardware_access':False}))
    if args.check and result['native_exit_code']:raise SystemExit(1)
