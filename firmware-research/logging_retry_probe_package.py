"""Fixed diagnostic/restore pair; unchanged owner installer and data adapter."""
import argparse
from hashlib import sha256
from pathlib import Path
import prepare_logging_network_trace as trace
import logging_network_status_package as template
from record_json import save

pair=template.isolated('logging_network_status_package')
ROOT,PRIVATE=trace.ROOT,trace.PRIVATE
BUILD,PAIR,RECOVERY=(PRIVATE/n for n in ('build-03','pair-02','recovery-02'))
TARGET_SHA='f8175b004728099c568946322110149f432416ebe417c6bd2968822c65e24968'
SECTORS=trace.base.workers.SECTORS
pair.status=trace
pair.ROOT,pair.PRIVATE,pair.BUILD,pair.PAIR,pair.RECOVERY=ROOT,PRIVATE,BUILD,PAIR,RECOVERY
pair.TARGET_SHA,pair.SECTORS=TARGET_SHA,SECTORS
isolated,assets,recovery,package_adapter=pair.isolated,pair.assets,pair.recovery,pair.package_adapter

def prepare():
    result=pair.prepare()
    result.update(status='UNSIGNED_RETRY_TRACE_AND_EXACT_LOGGING_RESTORE',new_rpc_handlers=0,
                  network_logic_changed=False,settings_changed=False,security_changed=False)
    for p in (Path(__file__),ROOT/'test_logging_retry_probe.py'):
        result['source_sha256'][p.relative_to(ROOT.parent).as_posix()]=sha256(p.read_bytes()).hexdigest()
    save(PAIR/'manifest.json',result);return result

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('action',choices=('prepare','prepare-recovery','check-recovery','check'));a=p.parse_args()
    if a.action=='prepare':r=prepare()
    elif a.action=='prepare-recovery':r=recovery().prepare(PAIR,RECOVERY)
    elif a.action=='check-recovery':r=recovery().check(PAIR,RECOVERY)
    else:
        for mode in ('diagnostic','restore'):assets(mode)
        r={'status':'RETRY_TRACE_PAIR_BYTES_VERIFIED_NO_HARDWARE'}
    print(r['status'])
