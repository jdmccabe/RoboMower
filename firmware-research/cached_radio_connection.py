"""One public LAN identity probe after the new accepted cached C1 installation.

Existing Windows policy only. No PIN, TCP authentication, files, installer,
restart or motion. Restore the vendor endpoint and public BLE role afterward.
"""
import json
from pathlib import Path
import shutil

import post_cleanup_radio_install as current
import current_radio_review as reviewed
from ram_flash_host import WorkerSession
from record_json import save
from storage_reply_wait import bind

original=current.host.fixed.isolated('native_autofota_connection.py','_current_c1_identity_probe')
host=original.host
OLD_PRIVATE=host.PRIVATE
host.PRIVATE=current.host.PRIVATE/'connection'
host.PLAN,host.PLAN_DIGEST,host.CLAIM=(host.PRIVATE/n for n in ('network-plan.json','network-plan.sha256','attempt.json'))
host.save=save
protocol=original.protocol
waiting_exchange=bind(WorkerSession).exchange
host.ConnectionSession=type('StorageWaitConnection',(protocol.ConnectionSession,),{'exchange':waiting_exchange})
previous_prepared=host.prepared


def prepared(config):
    current.preparation()
    acceptance=reviewed.accepted()
    run=reviewed.PARENT.resolve(strict=True)
    current.host.require(run.parent==current.host.PRIVATE.resolve(),'Current accepted diagnostic required')
    result=previous_prepared(config)
    result['status']='CURRENT_CACHED_C1_PUBLIC_LAN_PROBE_PREPARED_NOT_EXECUTED'
    result['current_diagnostic']={'run':run.relative_to(current.host.ROOT.parent).as_posix(),
        'result_sha256':current.host.fixed.sha((run/'result.json').read_bytes()),
        'causal_acceptance_sha256':current.host.fixed.sha(reviewed.ACCEPTANCE.read_bytes()),
        'causal_review_sha256':acceptance['review_result_sha256'],
        'install_plan_sha256':current.host.fixed.sha(current.host.PLAN.read_bytes())}
    for name in ('cached_radio_connection.py','storage_reply_wait.py','current_radio_review.py','test_cached_radio_connection.py'):
        result['sources']['firmware-research/'+name]=current.host.fixed.sha((current.host.ROOT/name).read_bytes())
    return result


host.prepared=prepared


def main(argv=None):
    # The old thirteen connection and five existing-policy tests have unchanged
    # dependencies; copy their exact evidence into the new sealed scope.
    host.PRIVATE.mkdir(parents=True,exist_ok=True)
    for name in ('connection-checks-v2.txt','policy-checks-v1.txt'):
        target=host.PRIVATE/name
        if not target.exists():shutil.copy2(OLD_PRIVATE/name,target)
        host.require(target.read_bytes()==(OLD_PRIVATE/name).read_bytes(),'Reused connection evidence changed')
    return original.launcher.main(argv)


if __name__=='__main__':raise SystemExit(main())
