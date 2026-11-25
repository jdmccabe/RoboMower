"""Offline fixed worker/restore pair for the native AutoFota getter correction.

No hardware or network entrypoint. Preparation, native checks and mocked
recovery use new artifacts. Signing is local and one-shot; this cannot install.
"""
import argparse
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import prepare_native_autofota_guard as patch
import prepare_stock_wifi_service_workers as common

ROOT,SECTORS=patch.original.ROOT,common.SECTORS
PRIVATE=ROOT/'private/native-autofota-service-20261114'
OUTPUT=PRIVATE/'packages'
RECOVERY=PRIVATE/'recovery'
PLAN=PRIVATE/'offline-qualification.json'
SOURCES=('native_autofota_workers.py','test_native_autofota_workers.py')
sha=patch.original.digest


def require(condition,message):
    if not condition:raise RuntimeError(message)


def isolated(filename,name):
    spec=importlib.util.spec_from_file_location(name,ROOT/filename)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


def builder():
    module=isolated('prepare_stock_wifi_service_workers.py','_native_autofota_fixed_pair')
    module.patch=patch
    original=module.build
    def build_pair(mode):
        payload,metadata,before,target=original(mode)
        metadata.update(payload_filename='cxu-'+sha(b'native-autofota-getter-v1/'+mode.encode()+payload)[:16]+'.bin',
                        status='UNSIGNED_NATIVE_AUTO_FOTA_WORKER_OFFLINE_ONLY')
        return payload,metadata,before,target
    module.build=build_pair
    return module


def build(mode):return builder().build(mode)


def policy_reuse():
    path=ROOT.parent/'docs/verification/fota-cache-read-live-2026-11-14.json'
    document=json.loads(path.read_text())
    raw=(ROOT/'private/fota-flag-snapshot-20261114/native-autofota-guard-checks.txt').read_bytes()
    text=raw.decode().replace('\r\n','\n')
    require(sha(raw)==document['additional_offline_proof_sha256']['native-autofota-guard-checks.txt']
            and 'Ran 13 tests' in text and '\nOK\n' in text and 'FAILED' not in text,
            'Original passing native getter/guard proof changed')
    for name,expected in document['source_sha256'].items():
        require(sha((ROOT.parent/name).read_bytes())==expected,'Native policy proof dependency changed: '+name)
    image=patch.build(patch.original.BASELINE.read_bytes())
    require(sha(image)==document['offline_correction']['candidate_sha256'],'Native policy bytes changed')
    return dict(basis='Unchanged policy bytes, production/test/dependency hashes and captured13 native checks. New worker/loader and recovery checks are mandatory below.',
                source_record_sha256=sha(path.read_bytes()),check_sha256=sha(raw),
                candidate_sha256=sha(image),source_sha256=document['source_sha256'])


def recovery_fixture():
    module=isolated('collector_read_recovery.py','_native_autofota_recovery_fixture')
    module.patch=SimpleNamespace(BASELINE=patch.original.BASELINE,BASE_SHA=patch.original.BASE_SHA,build=patch.build)
    module.package,module.DIRECTORY=common.workers,RECOVERY
    return module


def prepare():
    reused=policy_reuse()
    PRIVATE.mkdir(exist_ok=False)
    manifest=builder().prepare(OUTPUT)
    manifest.update(status='UNSIGNED_NATIVE_AUTO_FOTA_PAIR_OFFLINE_ONLY',policy_reuse=reused)
    manifest['source_sha256'].update({n:sha((ROOT/n).read_bytes()) for n in SOURCES})
    (OUTPUT/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    recovery=recovery_fixture().prepare()
    for name in SOURCES+('prepare_native_autofota_guard.py','test_native_autofota_guard.py','prepare_stock_wifi_service_workers.py'):
        recovery['sources'][name]=sha((ROOT/name).read_bytes())
    for path in (RECOVERY/'fixtures').iterdir():
        recovery['generated'][path.relative_to(RECOVERY).as_posix()]=sha(path.read_bytes())
    require(sha((RECOVERY/'fixtures/candidate-candidate.bin').read_bytes())==reused['candidate_sha256'],
            'Recovery fixture has another target')
    recovery['candidate_sha256']=reused['candidate_sha256']
    (RECOVERY/'preparation.json').write_text(json.dumps(recovery,indent=2)+'\n')
    return manifest


def qualification():
    reused=policy_reuse()
    manifest=json.loads((OUTPUT/'manifest.json').read_text())
    require(manifest['policy_reuse']==reused,'Policy reuse input changed')
    for name,expected in manifest['source_sha256'].items():
        require(sha((ROOT/name).read_bytes())==expected,'Worker preparation source changed: '+name)
    checks=(PRIVATE/'worker-loader-checks.txt').read_bytes()
    text=checks.decode().replace('\r\n','\n')
    require('Ran 11 tests' in text and '\nOK\n' in text and 'FAILED' not in text,'New exact worker/loader checks incomplete')
    recovery=json.loads((RECOVERY/'result.json').read_text())
    require(recovery['status']=='NEW_5_23_RECOVERY_15_OFFLINE_CASES_PASSED' and recovery['cases']==15
            and recovery['hardware_access'] is False and recovery['native_exit_code']==0
            and recovery['log_sha256']==sha((RECOVERY/'openocd.log').read_bytes())
            and recovery['preparation_sha256']==sha((RECOVERY/'preparation.json').read_bytes()),'Matching recovery evidence changed')
    preparation=json.loads((RECOVERY/'preparation.json').read_text())
    for name,expected in preparation['sources'].items():
        require(sha((ROOT/name).read_bytes())==expected,'Recovery source changed: '+name)
    for name,expected in preparation['generated'].items():
        require(sha((RECOVERY/name).read_bytes())==expected,'Recovery artifact changed: '+name)
    for mode in ('diagnostic','restore'):
        payload,metadata,before,target=build(mode)
        directory=OUTPUT/mode
        require(metadata==manifest['packages'][mode]
                and (directory/metadata['payload_filename']).read_bytes()==payload
                and (directory/'expected-before.bin').read_bytes()==before
                and (directory/'target-full.bin').read_bytes()==target,'Prepared fixed pair changed')
    return dict(status='NATIVE_AUTO_FOTA_FIXED_PAIR_OFFLINE_QUALIFIED_NOT_INSTALLED',
                policy_reuse=reused,manifest_sha256=sha((OUTPUT/'manifest.json').read_bytes()),
                worker_loader_checks=11,worker_loader_proof_sha256=sha(checks),simulated_recovery_cases=15,
                recovery_result_sha256=sha((RECOVERY/'result.json').read_bytes()),
                source_sha256={n:sha((ROOT/n).read_bytes()) for n in SOURCES},sectors=[5,23],
                baseline_sha256=patch.original.BASE_SHA,diagnostic_sha256=reused['candidate_sha256'],
                hardware_contacted=False,scope='Only offline fixed candidate/exact restore and matched recovery simulation.',
                limits='No host admission, transfer, activation, callback or cold-power-loss qualification. Current7b8 diagnostic remains unaccepted; this pair starts only from0ec baseline.')


def sign_pair():
    require(json.loads(PLAN.read_text())==qualification(),'New worker/recovery seal changed')
    import collector_read_trial as identity
    from owner_update_key import sign
    from cryptography.hazmat.primitives import serialization,hashes
    from cryptography.hazmat.primitives.asymmetric import padding
    public=(identity.KEY_DIRECTORY/'owner-public-key.der').read_bytes()
    require(sha(public)==identity.old.package.PUBLIC_SHA,'Installed owner public identity differs')
    with (PRIVATE/'signature-attempt.json').open('x') as f:
        json.dump({'qualification_sha256':sha(PLAN.read_bytes()),'scope':'Local signatures only; no upload/install path'},f)
    result={}
    for mode in ('diagnostic','restore'):
        payload,metadata,_,_=build(mode)
        path=OUTPUT/mode/metadata['payload_filename']
        sign(identity.KEY_DIRECTORY,path)
        signature=path.with_suffix('.sig').read_bytes()
        require(len(signature)==256,'RSA2048 signature required')
        serialization.load_der_public_key(public).verify(signature,payload,padding.PKCS1v15(),hashes.SHA256())
        result[mode]={'name':path.name,'payload_sha256':sha(payload),'signature_sha256':sha(signature)}
    (PRIVATE/'signatures.json').write_text(json.dumps(result,indent=2)+'\n')
    return result


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    actions=parser.add_mutually_exclusive_group()
    actions.add_argument('--prepare',action='store_true');actions.add_argument('--check-recovery',action='store_true')
    actions.add_argument('--seal',action='store_true');actions.add_argument('--sign',action='store_true')
    args=parser.parse_args(argv)
    if args.prepare:
        result=prepare()
        print(json.dumps({'status':result['status'],'packages':{m:r['payload_filename'] for m,r in result['packages'].items()}}))
    elif args.check_recovery:
        result=recovery_fixture().check()
        print(json.dumps({'status':result['status'],'cases':result['cases'],'hardware_access':False}))
        return result['native_exit_code']
    elif args.seal:
        result=qualification()
        with PLAN.open('x') as f:json.dump(result,f,indent=2)
        print(result['status'])
    elif args.sign:
        print(json.dumps({'status':'FIXED_NATIVE_AUTO_FOTA_PAIR_SIGNED_NOT_UPLOADED','packages':sign_pair()}))
    else:
        print('OFFLINE_NATIVE_AUTO_FOTA_PAIR_NO_ACTION')
    return 0


if __name__=='__main__':raise SystemExit(main())
