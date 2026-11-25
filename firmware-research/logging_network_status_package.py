"""Fixed status/restore pair, reusing the existing sector5/23 worker offline.

The exact old logging image is the restore, not factory firmware. This module
does not sign, upload, commission a receiver, install or open a radio.
"""
import argparse
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import sys

import prepare_logging_network_status as status
from record_json import save

ROOT,PRIVATE=status.ROOT,status.PRIVATE
sys.path.insert(0,str(ROOT.parent))
BUILD,PAIR,RECOVERY=(PRIVATE/name for name in ('build-03','pair-01','recovery-01'))
TARGET_SHA='1b130be7feb9e3dab13b30ea179c58c604810400ababbf67c947477317daeea2'
SECTORS=status.workers.SECTORS


def isolated(name):
    spec=importlib.util.spec_from_file_location('_network_status_'+name,ROOT/(name+'.py'))
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module


def package_adapter():
    helper=isolated('prepare_native_delivery')
    helper.BASELINE,helper.BASE_SHA=status.BASELINE,status.BASE_SHA
    def candidate(before,profile,build):
        from app.server.collector_listener import image_matches_profile
        image_matches_profile(before,profile)
        target=status.candidate(before,build)
        status.require(sha256(target).hexdigest()==TARGET_SHA,'Exact status candidate required.')
        return target
    helper.candidate=candidate
    return helper


def prepare():
    from app.server.onboard_host import read_profile
    result=package_adapter().prepare(PAIR,BUILD,read_profile(ROOT.parent/'app/private/onboard'))
    for path in (Path(__file__),status.SOURCE,Path(status.__file__)):
        result['source_sha256'][path.relative_to(ROOT.parent).as_posix()]=sha256(path.read_bytes()).hexdigest()
    result.update(status='UNSIGNED_READ_ONLY_NETWORK_STATUS_AND_EXACT_LOGGING_RESTORE',
                  feature_credit=False,network_configuration_changes=0)
    save(PAIR/'manifest.json',result);return result


def assets(mode):
    status.require(mode in ('diagnostic','restore'),'Only the fixed status/restore pair is allowed.')
    manifest=json.loads((PAIR/'manifest.json').read_bytes())
    status.require(manifest['baseline_sha256']==status.BASE_SHA and manifest['target_sha256']==TARGET_SHA
        and manifest['sectors']==[5,23] and manifest['encryption_added'] is False,'Status pair differs.')
    for name,digest in manifest['source_sha256'].items():
        status.require(sha256((ROOT.parent/name).read_bytes()).hexdigest()==digest,'Package source changed: '+name)
    status.artifact(BUILD)
    row=manifest['packages'][mode];folder=PAIR/mode;payload=(folder/row['payload_filename']).read_bytes()
    before,after=((folder/name).read_bytes() for name in ('expected-before.bin','target-full.bin'))
    expected=(status.BASE_SHA,TARGET_SHA) if mode=='diagnostic' else (TARGET_SHA,status.BASE_SHA)
    status.require(len(payload)==266240 and sha256(payload).hexdigest()==row['sha256']
        and tuple(sha256(i).hexdigest() for i in (before,after))==expected
        and payload[0x1000:]==b''.join(after[o:o+0x20000] for _,o in SECTORS),'Exact status worker/image differs.')
    return dict(name=row['payload_filename'],payload=payload,before=before,after=after,
                before_sha256=expected[0],after_sha256=expected[1])


def recovery():
    helper=isolated('native_delivery_recovery');helper.package=package_adapter();return helper


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=('prepare','prepare-recovery','check-recovery','check'))
    args=parser.parse_args()
    if args.action=='prepare':result=prepare()
    elif args.action=='prepare-recovery':result=recovery().prepare(PAIR,RECOVERY)
    elif args.action=='check-recovery':result=recovery().check(PAIR,RECOVERY)
    else:
        for mode in ('diagnostic','restore'):assets(mode)
        result=dict(status='READ_ONLY_STATUS_PAIR_BYTES_VERIFIED_NO_HARDWARE')
    print(json.dumps({k:result[k] for k in ('status','hardware_access','hardware_contacted','target_sha256') if k in result}))
