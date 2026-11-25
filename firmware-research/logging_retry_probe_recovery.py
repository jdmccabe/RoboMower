"""New offline fixture for an identical sector5; physical recovery is unchanged."""
from hashlib import sha256
import json
from pathlib import Path
import logging_retry_probe_package as package
from record_json import save

def prepare():
    before=package.assets('diagnostic')['before'];after=package.assets('diagnostic')['after']
    package.trace.require(before[0x20000:0x40000]==after[0x20000:0x40000]
        and before[0x1e0000:]!=after[0x1e0000:],'Only equal-sector5 trace pair admitted.')
    result=package.recovery().prepare(package.PAIR,package.RECOVERY)
    path=package.RECOVERY/'collector-read-recovery-test.tcl';text=path.read_text()
    # Canonicalize the mock's initial sector5 label to original when its
    # candidate bytes are already identical. Keep every failure and safety
    # assertion, the erased-sector case and the actual recovery controller.
    for old,new in (
        ('set s5 candidate;set s23 candidate;', 'set s5 original;set s23 candidate;'),
        ('{set s5 candidate;set s23 erased}', '{set s5 original;set s23 erased}')):
        package.trace.require(text.count(old)==1,'Exact old recovery fixture shape required.')
        text=text.replace(old,new)
    path.write_text(text)
    result['generated'][path.name]=sha256(path.read_bytes()).hexdigest()
    result['sources'][Path(__file__).name]=sha256(Path(__file__).read_bytes()).hexdigest()
    result['fixture_equivalence']='Sector5 candidate and original bytes are identical; initial symbolic state canonicalized. No assertion or physical controller changed.'
    save(package.RECOVERY/'preparation.json',result);return result

def check():return package.recovery().check(package.PAIR,package.RECOVERY)

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('action',choices=('prepare','check'));a=p.parse_args()
    print({'prepare':prepare,'check':check}[a.action]()['status'])
