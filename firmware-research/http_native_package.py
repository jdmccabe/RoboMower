"""Fixed native HTTP 7/23 assets and isolated offline recovery; no hardware."""
import argparse
from hashlib import sha256
import importlib.util
import inspect
import json
from pathlib import Path
import re
from types import SimpleNamespace
import http_native_workers as workers
import prepare_http_native as patch
ROOT=patch.ROOT
PRIVATE=ROOT/'private/logging-http-native-20261128/revision-02'
BUILD=PRIVATE/'native-build-01'
PAIR=PRIVATE/'pair-01'
RECOVERY=PRIVATE/'recovery-01'
TARGET_SHA='b9348746724d78de116f353037a72aa961be58ca7f52534061d21992be606123'
INSTALL_BEFORE=ROOT/'private/logging-http-native-20261128/pair-01/diagnostic/target-full.bin'
INSTALL_BEFORE_SHA='b364de71e2b4f48f2d1899ff155b213b663eb498ddbc4144075b6e1f4b29bcec'
SECTORS=patch.SECTORS
require=patch.require

def digest(path):return sha256(Path(path).read_bytes()).hexdigest()
def isolated(name):
    spec=importlib.util.spec_from_file_location('_http_native_'+name,ROOT/(name+'.py'))
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m

def assets(mode):
    require(mode in ('diagnostic','restore'),'Only the fixed HTTP/update restore pair is supported.')
    m=json.loads((PAIR/'manifest.json').read_bytes())
    require(m['baseline_sha256']==patch.BASE_SHA and m['target_sha256']==TARGET_SHA and
            m['install_before_sha256']==INSTALL_BEFORE_SHA and m['sectors']==[7,23] and m['signed'] is False and m['encryption_added'] is False,'Wrong fixed 7/23 pair.')
    for name,expected in m['source_sha256'].items():require(digest(ROOT.parent/name)==expected,'Pair source changed: '+name)
    require(digest(BUILD/'manifest.json')==m['build_manifest_sha256'],'Build manifest differs.')
    before=patch.BASELINE.read_bytes();after,proof=patch.candidate(before,BUILD)
    require(sha256(after).hexdigest()==TARGET_SHA,'Reconstructed candidate differs.')
    row=m['packages'][mode];name=row['payload_filename']
    require(re.fullmatch(r'cxu-[0-9a-f]{16}\.bin',name),'Reserved fixed package name required.')
    raw=(PAIR/mode/name).read_bytes()
    installed=INSTALL_BEFORE.read_bytes();require(sha256(installed).hexdigest()==INSTALL_BEFORE_SHA,'Install preimage differs.')
    expected=(installed,after) if mode=='diagnostic' else (after,before)
    require(len(raw)==266240 and sha256(raw).hexdigest()==row['sha256'] and
            raw[0x1000:]==b''.join(expected[1][o:o+0x20000] for _,o in SECTORS),'Fixed package differs.')
    require(tuple((PAIR/mode/n).read_bytes() for n in ('expected-before.bin','target-full.bin'))==expected,
            'Full expected images differ.')
    require((row['expected_before_sha256'],row['target_sha256'])==tuple(sha256(b).hexdigest() for b in expected),
            'Package metadata identity differs.')
    return dict(name=name,payload=raw,before=expected[0],after=expected[1],
                before_sha256=sha256(expected[0]).hexdigest(),after_sha256=sha256(expected[1]).hexdigest())

def recovery():
    before=patch.BASELINE.read_bytes();after=assets('diagnostic')['after']
    m=isolated('collector_read_recovery')
    m.DIRECTORY=RECOVERY;m.patch=SimpleNamespace(BASELINE=patch.BASELINE,BASE_SHA=patch.BASE_SHA,
        build=lambda data:after if data==before else None)
    m.package=SimpleNamespace(SECTORS=SECTORS,replace_once=workers.once)
    def controller():
        s=(ROOT/'verified_worker_recovery.tcl').read_text()
        s=workers.once(s,'{0 0x40000 0x60000 0x180000}','{0 0x60000 0x80000 0x160000}')
        require(s.count('{6 0x40000 23 0x1E0000}')==2,'Recovery geometry anchors differ.')
        return s.replace('{6 0x40000 23 0x1E0000}','{7 0x60000 23 0x1E0000}').replace('6/23','7/23')
    def adapt(s):
        return re.sub(r'\bs6\b','s7',s.replace('sector==6','sector==7').replace('(06|23)','(07|23)'))
    def mock_prefix():
        s=(ROOT/'test_440iq_first_write.tcl').read_text();s=s[:s.index('set fw_artifacts ')]
        s=workers.once(s,'in {6 23}','in {7 23}')
        for old,new in (('$number eq "06" ? 6 : 23','$number eq "07" ? 7 : 23'),
                        ('$offset==0x40000','$offset==0x60000'),('$address==0x08040000','$address==0x08060000'),
                        ('set number 06;','set number 07;')):s=workers.once(s,old,new)
        return adapt(s)
    def fault_test():
        s=(ROOT/'test_verified_worker_recovery.tcl').read_text();anchor='source [find verified_worker_recovery.tcl]\n'
        require(s.count(anchor)==1,'Recovery source anchor differs.')
        s='source [find collector-read-recovery-mock.tcl]\nsource [find collector-read-recovery.tcl]\n'+s.split(anchor,1)[1]
        for old,new in (('$number eq "06" ? 6 : 23','$number eq "07" ? 7 : 23'),
                        ('$offset==0x40000','$offset==0x60000'),('{134479872 136183808}','{134610944 136183808}'),
                        ('set number 06;','set number 07;'),('$erases eq "6" && $writes eq "6"','$erases eq "7" && $writes eq "7"')):
            s=workers.once(s,old,new)
        return adapt(s)
    m.controller,m.mock_prefix,m.fault_test=controller,mock_prefix,fault_test
    source=workers.once(inspect.getsource(m.prepare),'((first, 0x20000), (second, 0x1E0000))',
                        '((first, 0x60000), (second, 0x1E0000))')
    source=workers.once(source,'bad[0x40000] ^= 1','bad[0x80000] ^= 1')
    exec(compile(source,str(__file__)+':recovery-prepare','exec'),m.__dict__)
    source=workers.once(inspect.getsource(m.check),'NEW_5_23_RECOVERY_15_OFFLINE_CASES_PASSED',
                        'NEW_7_23_RECOVERY_15_OFFLINE_CASES_PASSED')
    exec(compile(source,str(__file__)+':recovery-check','exec'),m.__dict__)
    return m

def prepare_recovery():
    m=recovery();record=m.prepare()
    require(digest(RECOVERY/'fixtures/candidate-candidate.bin')==TARGET_SHA,'Recovery fixture candidate differs.')
    record['sources'][Path(__file__).name]=digest(__file__)
    record['pair_manifest_sha256']=digest(PAIR/'manifest.json')
    for p in (RECOVERY/'fixtures').iterdir():record['generated'][p.relative_to(RECOVERY).as_posix()]=digest(p)
    (RECOVERY/'preparation.json').write_bytes((json.dumps(record,indent=2)+'\n').encode())
    return record

def check_recovery():
    record=json.loads((RECOVERY/'preparation.json').read_bytes())
    require(record['pair_manifest_sha256']==digest(PAIR/'manifest.json'),'Recovery pair drifted.')
    return recovery().check()

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('action',choices=('check','prepare-recovery','check-recovery'));a=p.parse_args()
    if a.action=='check':
        for mode in ('diagnostic','restore'):assets(mode)
        print('HTTP_NATIVE_FIXED_7_23_PAIR_BYTES_VERIFIED_NO_HARDWARE')
    else:print({'prepare-recovery':prepare_recovery,'check-recovery':check_recovery}[a.action]()['status'])
