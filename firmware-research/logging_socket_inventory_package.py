"""Fixed read-only socket inventory and exact baseline restore, offline only."""
import argparse
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
import prepare_logging_socket_inventory as trace
import logging_network_status_package as original
from record_json import save

pair=original.isolated('logging_network_status_package')
ROOT,PRIVATE=trace.ROOT,trace.PRIVATE
BUILD,PAIR,RECOVERY=(PRIVATE/n for n in ('build-04','pair-03','recovery-01'))
TARGET_SHA='fe4eebf989c242b05c7437eb5d19e784ed5885395b23cfac3ef315869f294d44'
SECTORS=trace.template.base.workers.SECTORS
pair.status=SimpleNamespace(ROOT=ROOT,PRIVATE=PRIVATE,BASELINE=trace.BASELINE,BASE_SHA=trace.BASE_SHA,
    SOURCE=trace.template.SOURCE,__file__=trace.__file__,candidate=trace.candidate,
    artifact=trace.artifact,require=trace.require)
pair.ROOT,pair.PRIVATE,pair.BUILD,pair.PAIR,pair.RECOVERY=ROOT,PRIVATE,BUILD,PAIR,RECOVERY
pair.TARGET_SHA,pair.SECTORS=TARGET_SHA,SECTORS
isolated,assets,recovery,package_adapter=pair.isolated,pair.assets,pair.recovery,pair.package_adapter

def prepare():
    result=pair.prepare()
    result.update(status='UNSIGNED_SOCKET_INVENTORY_AND_EXACT_RESTORE',new_rpc_handlers=0,
        network_logic_changed=False,settings_changed=False,security_changed=False)
    for path in (Path(__file__),ROOT/'test_logging_socket_inventory.py'):
        result['source_sha256'][path.relative_to(ROOT.parent).as_posix()]=sha256(path.read_bytes()).hexdigest()
    save(PAIR/'manifest.json',result);return result

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('action',choices=('prepare','check'));a=p.parse_args()
    if a.action=='prepare':print(prepare()['status'])
    else:
        for mode in ('diagnostic','restore'):assets(mode)
        print('SOCKET_INVENTORY_PAIR_BYTES_VERIFIED_NO_HARDWARE')
