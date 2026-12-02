"""Fixed complete native framed logger/update/restore artifacts. Offline only."""
import argparse
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import http_native_workers as workers
import prepare_http_native as patch
ROOT=patch.ROOT
PRIVATE=ROOT/'private/logging-http-native-20261128/revision-04'
BUILD=PRIVATE/'native-build-03'
PAIR=PRIVATE/'pair-02'
RECOVERY=PRIVATE/'recovery-02'
BUILD_SHA='788436035d4facbb907301fda7f2d6a7b457c07c2ca41468ae69aa277630134e'
INSTALL_BEFORE=ROOT/'private/logging-http-native-20261128/revision-03/pair-01/diagnostic/target-full.bin'
INSTALL_BEFORE_SHA='fb8c5c42d00f004bbd97ec8e5e5d14e2c43566d9b9b7a1c043ad4f5ee475a634'
SECTORS=patch.SECTORS
require=patch.require

def digest(path):return sha256(Path(path).read_bytes()).hexdigest()
def isolated(name):
    spec=importlib.util.spec_from_file_location('_native_log_'+name,ROOT/(name+'.py'))
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module

def candidate():
    m=json.loads((BUILD/'manifest.json').read_bytes())
    require(m['transport']=='native-framed' and m['diagnostic_version']==2 and m['sha256']==BUILD_SHA,
            'Only the fixed complete framed build is supported.')
    return patch.candidate(patch.BASELINE.read_bytes(),BUILD)

# Derived only from two pinned byte inputs, never a caller-provided digest.
TARGET_SHA=sha256(candidate()[0]).hexdigest()

def prepare():
    baseline=patch.BASELINE.read_bytes();current=INSTALL_BEFORE.read_bytes();target,proof=candidate()
    require(digest(INSTALL_BEFORE)==INSTALL_BEFORE_SHA and digest(patch.BASELINE)==patch.BASE_SHA,
            'Exact current image and accepted baseline required.')
    require(current[:0x60000]==target[:0x60000] and current[0x80000:0x1e0000]==target[0x80000:0x1e0000],
            'The fixed7/23 worker cannot change other sectors.')
    require(not PAIR.exists(),'Prepare a new immutable pair, never replace an old one.')
    builder=workers.isolated_builder(baseline,target);PAIR.mkdir(parents=True)
    manifest=dict(status='UNSIGNED_NATIVE_FRAMED_FIXED_7_23_PAIR_REQUIRES_QUALIFICATION',signed=False,installed=False,
        hardware_contacted=False,encryption_added=False,baseline_sha256=patch.BASE_SHA,target_sha256=TARGET_SHA,
        install_before_sha256=INSTALL_BEFORE_SHA,sectors=[7,23],image=proof,packages={})
    for mode,after,before in [('diagnostic',target,current),('restore',baseline,target)]:
        raw,metadata=builder.build(baseline,after)
        require(len(raw)==266240 and raw[0x1000:]==b''.join(after[o:o+0x20000] for _,o in SECTORS),'Complete fixed afterimages required.')
        name='cxu-'+sha256(b'native-framed-7-23/'+mode.encode()+raw).hexdigest()[:16]+'.bin'
        metadata.update(status='UNSIGNED_NATIVE_FRAMED_FIXED_WORKER',expected_before_sha256=sha256(before).hexdigest(),
            payload_filename=name,adapter=builder.adapter,encryption_added=False)
        folder=PAIR/mode;folder.mkdir();(folder/name).write_bytes(raw)
        (folder/'expected-before.bin').write_bytes(before);(folder/'target-full.bin').write_bytes(after)
        for number,offset in SECTORS:(folder/f'target-sector-{number:02d}.bin').write_bytes(after[offset:offset+0x20000])
        (folder/'manifest.json').write_text(json.dumps(metadata,indent=2)+'\n',encoding='utf-8',newline='\n');manifest['packages'][mode]=metadata
    manifest['source_sha256']={p.relative_to(ROOT.parent).as_posix():digest(p) for p in [Path(__file__),ROOT/'http_native_workers.py',ROOT/'prepare_http_native.py',ROOT/'prepare_ram_flash_worker.py']}
    manifest['build_manifest_sha256']=digest(BUILD/'manifest.json');(PAIR/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8',newline='\n')
    return manifest

def assets(mode):
    require(mode in ['diagnostic','restore'],'Fixed update or matching restore only.')
    manifest=json.loads((PAIR/'manifest.json').read_bytes())
    require(manifest['status']=='UNSIGNED_NATIVE_FRAMED_FIXED_7_23_PAIR_REQUIRES_QUALIFICATION' and
        manifest['baseline_sha256']==patch.BASE_SHA and manifest['install_before_sha256']==INSTALL_BEFORE_SHA and
        manifest['target_sha256']==TARGET_SHA and manifest['sectors']==[7,23] and manifest['signed'] is False and
        manifest['encryption_added'] is False,'Fixed framed pair differs.')
    require(digest(BUILD/'manifest.json')==manifest['build_manifest_sha256'],'Build manifest drifted.')
    for name,expected in manifest['source_sha256'].items():require(digest(ROOT.parent/name)==expected,'Pair source drifted:'+name)
    target,_=candidate();baseline=patch.BASELINE.read_bytes();current=INSTALL_BEFORE.read_bytes()
    expected=(current,target) if mode=='diagnostic' else (target,baseline)
    row=manifest['packages'][mode];folder=PAIR/mode;raw=(folder/row['payload_filename']).read_bytes()
    require(len(raw)==266240 and sha256(raw).hexdigest()==row['sha256'] and
        raw[0x1000:]==b''.join(expected[1][o:o+0x20000] for _,o in SECTORS),'Payload bytes differ.')
    require(tuple((folder/n).read_bytes() for n in ['expected-before.bin','target-full.bin'])==expected,'Complete images differ.')
    require((row['expected_before_sha256'],row['target_sha256'])==tuple(sha256(x).hexdigest() for x in expected),'Image metadata differs.')
    return dict(name=row['payload_filename'],payload=raw,before=expected[0],after=expected[1],
        before_sha256=sha256(expected[0]).hexdigest(),after_sha256=sha256(expected[1]).hexdigest())

def recovery_adapter():
    # Reuse the unchanged qualified7/23 controller geometry and15 fault cases.
    old=isolated('http_native_package');old.assets=assets;old.PRIVATE=PRIVATE;old.BUILD=BUILD
    old.PAIR=PAIR;old.RECOVERY=RECOVERY;old.TARGET_SHA=TARGET_SHA
    return old

def prepare_recovery():
    old=recovery_adapter();record=old.prepare_recovery()
    record['sources'][Path(__file__).name]=digest(__file__)
    (RECOVERY/'preparation.json').write_text(json.dumps(record,indent=2)+'\n',encoding='utf-8',newline='\n')
    return record

def check_recovery():return recovery_adapter().check_recovery()

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('action',choices=['prepare','check','prepare-recovery','check-recovery']);args=parser.parse_args()
    if args.action=='prepare':print(prepare()['status'],TARGET_SHA)
    elif args.action=='check':
        for mode in ['diagnostic','restore']:assets(mode)
        print('NATIVE_FRAMED_PAIR_EXACT_BYTES_VERIFIED',TARGET_SHA)
    else:print({'prepare-recovery':prepare_recovery,'check-recovery':check_recovery}[args.action]()['status'])
