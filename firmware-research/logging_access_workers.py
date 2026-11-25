"""Matched read-only logging-access/C1-restore pair; offline by default."""
from pathlib import Path
from types import SimpleNamespace

import native_autofota_workers as prior
import prepare_logging_access as patch

ROOT=patch.native.ROOT
scope=prior.isolated('native_autofota_workers.py','_logging_access_worker_scope')
scope.PRIVATE=ROOT/'private/logging-access-20261119'
scope.OUTPUT=scope.PRIVATE/'packages';scope.RECOVERY=scope.PRIVATE/'recovery'
scope.PLAN=scope.PRIVATE/'offline-qualification.json'
scope.SOURCES=('logging_access_workers.py','test_logging_access_workers.py','prepare_logging_access.py','test_logging_access.py')
before=prior.OUTPUT/'diagnostic/target-full.bin'
if patch.sha(before.read_bytes())!=patch.C1_SHA:raise ValueError('Exact accepted C1 rollback artifact required')
scope.patch=SimpleNamespace(original=SimpleNamespace(BASELINE=before,BASE_SHA=patch.C1_SHA,ROOT=ROOT),
                            build=patch.build,__file__=patch.__file__,LAN_SOURCE=patch.c1.LAN_SOURCE)


def builder():
    h=prior.isolated('prepare_stock_wifi_service_workers.py','_logging_access_fixed_pair')
    h.patch=scope.patch
    fixed_builder=h.workers.isolated_builder
    h.workers=SimpleNamespace(**vars(h.workers))

    def adapted():
        result=fixed_builder()
        result.BASE_SHA=patch.C1_SHA;result.BASELINE=before;result.diagnostic=patch.build
        return result

    h.workers.isolated_builder=adapted
    original=h.build

    def pair(mode):
        raw,meta,preimage,target=original(mode)
        meta.update(payload_filename='cxu-'+patch.sha(b'logging-access-v1/'+mode.encode()+raw)[:16]+'.bin',
                    status='UNSIGNED_LOGGING_ACCESS_FIXED_PAIR')
        return raw,meta,preimage,target

    h.build=pair
    return h


def policy_proof():
    check=scope.PRIVATE.with_name('logging-access-checks-20261119')/'policy.txt'
    text=check.read_text().replace('\r\n','\n')
    scope.require('Ran 5 tests' in text and '\nOK\n' in text and 'FAILED' not in text,
                  'Five matching native logging-policy checks required')
    image=patch.build(before.read_bytes())
    return {'basis':'New read-only policy instructions executed against exact C1; original setter/acquisition permissions and C1 connection guard retained.',
            'candidate_sha256':patch.sha(image),'before_sha256':patch.C1_SHA,
            'check_sha256':patch.sha(check.read_bytes()),
            'source_sha256':{'firmware-research/'+n:patch.sha((ROOT/n).read_bytes()) for n in scope.SOURCES}}


scope.builder=builder
scope.policy_reuse=policy_proof
build=lambda mode:builder().build(mode)
scope.build=build


def __getattr__(name):return getattr(scope,name)


if __name__=='__main__':raise SystemExit(scope.main())
