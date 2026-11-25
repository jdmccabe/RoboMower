"""Prepare the fixed6/23 workers for the verified0ec500 image, offline only.

The existing builder is loaded into an isolated module, with a different pinned
baseline. Its source/template/geometry are unchanged; accepted old modules and
plans remain untouched. Signing is a separate explicit action.
"""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import secrets
import struct
import ram_worker_package as old
import wireless_verifier_host as verifier

ROOT=verifier.ROOT
PRIVATE=ROOT/'private/verified-worker-updates-20261030'
PACKAGES=PRIVATE/'packages'
BASELINE=verifier.ARTIFACTS/'candidate-full.bin'
BASE_SHA=verifier.CANDIDATE_SHA
DIAG_SHA='5cc60abdd609f8dc076a9eb84d97fa20a8cc007a72c069f148492f4f264ce81c'
SPECS={
    'diagnostic':('cxu-bf74fa531cf04c04.bin','f24864d5fba18a7a59626483fcef81729b816b7f55b82e56ed7bfc3a30dfbc73',BASE_SHA,DIAG_SHA),
    'restore':('cxu-dd753bdd36455597.bin','c2115bb711ceaa15c0f233671adfff72befa61f4e58f0fbcc4ed43694882fda5',DIAG_SHA,BASE_SHA),
}
QUALIFICATION=verifier.PRIVATE/'install-20261030T062346571685Z/qualification-result.json'
KEY_DIRECTORY=ROOT/'private/owner-updater-20261024/owner-key'
PUBLIC_SHA=old.PUBLIC
RECOVERY_PROOF='recovery-offline-20261030T134545277175Z'
SIGN_SOURCES=('prepare_verified_workers.py','test_verified_workers.py','prepare_ram_flash_worker.py',
              'test_ram_flash_worker.py','verified_worker_recovery_host.py','verified_worker_recovery.tcl',
              'test_verified_worker_recovery.tcl','run_verified_worker_recovery_offline.py',
              'test_verified_worker_recovery_host.py','owner_update_key.py')
SIGN_PROOFS=('native-worker-model-v1.txt','recovery-host-checks-v1.txt',RECOVERY_PROOF+'/result.json',
             RECOVERY_PROOF+'/openocd.log','packages/manifest.json')

def sha(data):return hashlib.sha256(data).hexdigest()
def require(condition,message):
    if not condition:raise RuntimeError(message)
def save(path,value):path.write_text(json.dumps(value,indent=2))

def admitted_baseline():
    verifier.preparation();q=json.loads(QUALIFICATION.read_text())
    require(q['status']=='IMAGE_WIRELESS_CHECKS_AND_CURRENT_HOME_ACCEPTED_WITH_WAKE_NOTE'
        and q['candidate_sha256']==BASE_SHA and q['owner_current_home_reported'] is True,
        'Verified image and current owner home-screen report required')
    for field in ('startup','postboot','wireless','morning_wireless'):
        path=Path(q[field+'_result']).resolve(strict=True)
        require(path.is_relative_to(verifier.PRIVATE.resolve()) and sha(path.read_bytes())==q[field+'_result_sha256'],
                'Qualification witness changed '+field)
    image=BASELINE.read_bytes();require(len(image)==0x200000 and sha(image)==BASE_SHA,'Exact0ec500 baseline required')
    witness=json.loads(Path(q['postboot_result']).read_text())
    require(witness['status']=='VERIFIER_BOOTSTRAP_COMPLETE_POSTBOOT_IMAGE_VERIFIED'
        and (Path(q['postboot_result']).parent/'full-flash.bin').read_bytes()==image,'Physical baseline witness differs')
    for field in ('wireless','morning_wireless'):
        record=json.loads(Path(q[field+'_result']).read_text())
        require(record['status']=='ALL_128_BLOCK_FINGERPRINTS_MATCH_FULL_EXPECTED_IMAGE','Wireless witness incomplete')
        verifier.check_blocks(record['blocks'],image)
    return image

def isolated_builder():
    old.validate_preparation()
    spec=importlib.util.spec_from_file_location('_fixed_verified0ec_worker_builder',ROOT/'prepare_ram_flash_worker.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    module.BASE_SHA=BASE_SHA;module.BASELINE=BASELINE
    require(module.SECTORS==((6,0x40000),(23,0x1e0000)) and module.SIZE==266240,'Unchanged fixed geometry required')
    return module

def prepare():
    base=admitted_baseline();worker=isolated_builder();target=worker.diagnostic(base)
    require(not PACKAGES.exists(),'Preserve existing package preparation')
    PACKAGES.mkdir(parents=True)
    manifests={}
    for mode,image in (('diagnostic',target),('restore',base)):
        directory=PACKAGES/mode;directory.mkdir()
        payload,metadata=worker.build(base,image)
        name='cxu-'+secrets.token_hex(8)+'.bin'
        (directory/name).write_bytes(payload);(directory/'baseline-full.bin').write_bytes(base)
        (directory/'target-full.bin').write_bytes(image)
        metadata.update(payload_filename=name,status='UNSIGNED_NEW_BASELINE_WORKER_MMIO_TESTS_PENDING')
        save(directory/'manifest.json',metadata);manifests[mode]=metadata
    recovery=PACKAGES/'recovery';recovery.mkdir()
    (recovery/'baseline-full.bin').write_bytes(base)
    for sector,offset in ((6,0x40000),(23,0x1e0000)):(recovery/f'baseline-sector-{sector:02d}.bin').write_bytes(base[offset:offset+0x20000])
    manifest=dict(status='UNSIGNED_MATCHED_PACKAGES_AND_RECOVERY_BYTES_PREPARED_NOT_STAGED',baseline_sha256=BASE_SHA,
        diagnostic_sha256=sha(target),packages=manifests,qualification_sha256=sha(QUALIFICATION.read_bytes()),
        builder_source_sha256=sha((ROOT/'prepare_ram_flash_worker.py').read_bytes()),
        scope='Only fixed diagnostic Random.c->Random.C and exact0ec500 restoration, sectors6/23. Same RAM worker template/guards and explicit branch relocation checks; new CRC literals and afterimage bytes require fresh model tests.',
        limits='No signature, transfer, staging or physical worker execution. New recovery controller/host qualification required before execution; no cold-power-loss claim.')
    save(PACKAGES/'manifest.json',manifest);return manifest

def bundle(mode,signed=False):
    require(mode in ('diagnostic','restore'),'Fixed mode required')
    manifest=json.loads((PACKAGES/'manifest.json').read_text());entry=manifest['packages'][mode]
    directory=PACKAGES/mode;name=entry['payload_filename']
    pinned_name,pinned_payload,pinned_before,pinned_after=SPECS[mode]
    require(name==pinned_name and entry['sha256']==pinned_payload and entry['target_sha256']==pinned_after,
            'Only the two pinned new-baseline packages are allowed')
    payload=(directory/name).read_bytes();base=(directory/'baseline-full.bin').read_bytes();target=(directory/'target-full.bin').read_bytes()
    require(sha(base)==BASE_SHA and len(base)==len(target)==0x200000 and sha(payload)==entry['sha256']
        and sha(target)==entry['target_sha256'] and len(payload)==266240,'Prepared fixed bytes differ')
    require(payload[0x1000:]==target[0x40000:0x60000]+target[0x1e0000:],'Worker data differs from exact afterimage')
    files={name:payload}
    if signed:
        from cryptography.hazmat.primitives import hashes,serialization
        from cryptography.hazmat.primitives.asymmetric import padding
        public=(KEY_DIRECTORY/'owner-public-key.der').read_bytes();require(sha(public)==PUBLIC_SHA,'Owner public identity changed')
        signature=(directory/name).with_suffix('.sig').read_bytes()
        require(len(signature)==256,'RSA2048 signature required')
        serialization.load_der_public_key(public).verify(signature,payload,padding.PKCS1v15(),hashes.SHA256())
        files[Path(name).with_suffix('.sig').name]=signature
    before=base if mode=='diagnostic' else (PACKAGES/'diagnostic/target-full.bin').read_bytes()
    require(sha(before)==pinned_before and sha(target)==pinned_after,'Pinned before/after image differs')
    first=struct.pack('<5I',1,len(payload),sum(payload)&0xffffffff,0,24)
    return dict(mode=mode,name=name,payload=payload,files=files,before=before,target=target,
                before_sha=sha(before),after_sha=sha(target),header=first+struct.pack('<I',sum(first)))

def pre_signing():
    # Refuse signatures until the new bytes passed native model tests and the
    # matching recovery path has its own recorded qualification.
    gate=json.loads((PRIVATE/'pre-signing-qualification.json').read_text())
    require(gate['status']=='NEW_WORKERS_AND_MATCHING_RECOVERY_OFFLINE_QUALIFIED'
        and gate['baseline_sha256']==BASE_SHA and set(gate['sources'])==set(SIGN_SOURCES)
        and set(gate['proofs'])==set(SIGN_PROOFS),'Complete new-baseline offline qualification required before signing')
    for name,digest in gate['sources'].items():require(sha((ROOT/name).read_bytes())==digest,'Qualified source changed '+name)
    for name,digest in gate['proofs'].items():require(sha((PRIVATE/name).read_bytes())==digest,'Qualified proof changed '+name)
    for filename,count in (('native-worker-model-v1.txt',10),('recovery-host-checks-v1.txt',5)):
        text=(PRIVATE/filename).read_text().replace('\r\n','\n')
        require(f'Ran {count} tests' in text and '\nOK\n' in text and 'FAILED' not in text,'Required native/host tests incomplete')
    record=json.loads((PRIVATE/RECOVERY_PROOF/'result.json').read_text())
    require(record['status']=='MATCHED_RECOVERY_15_OFFLINE_CASES_PASSED' and record['cases']==15
        and record['native_exit_code']==0 and record['hardware_access'] is False and record['baseline_sha256']==BASE_SHA
        and record['log_sha256']==sha((PRIVATE/RECOVERY_PROOF/'openocd.log').read_bytes()),'Matching recovery controller proof incomplete')
    import verified_worker_recovery_host as recovery
    recovery.preparation()
    for mode in SPECS:bundle(mode)
    return gate

def sign():
    pre_signing()
    from owner_update_key import sign as owner_sign
    results={}
    for mode in ('diagnostic','restore'):
        spec=bundle(mode);results[mode]=owner_sign(KEY_DIRECTORY,PACKAGES/mode/spec['name']);bundle(mode,signed=True)
    save(PACKAGES/'signatures.json',dict(status='BOTH_FIXED_WORKERS_SIGNED_NOT_UPLOADED_OR_STAGED',packages=results))
    return results

def validate_preparation():
    admitted_baseline();pre_signing()
    record=json.loads((PACKAGES/'signatures.json').read_text())
    require(record['status']=='BOTH_FIXED_WORKERS_SIGNED_NOT_UPLOADED_OR_STAGED'
        and set(record['packages'])==set(SPECS),'Both fixed signed packages required')
    for mode in SPECS:
        spec=bundle(mode,signed=True);item=record['packages'][mode]
        signature=spec['files'][Path(spec['name']).with_suffix('.sig').name]
        require(item['payload_sha256']==sha(spec['payload']) and item['signature_sha256']==sha(signature)
            and item['public_der_sha256']==PUBLIC_SHA,'Signature evidence differs')
    return record

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--prepare',action='store_true');parser.add_argument('--sign',action='store_true')
    args=parser.parse_args();require(not(args.prepare and args.sign),'Preparation and signing are separate steps')
    if args.prepare:print(json.dumps(prepare(),indent=2))
    elif args.sign:print(json.dumps(sign(),indent=2))
    else:admitted_baseline();print('VERIFIED_BASELINE_ADMITTED_OFFLINE_NO_HARDWARE_ACCESS')
