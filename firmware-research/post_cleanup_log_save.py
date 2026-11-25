"""One new normal log-save control after verified owner-package cleanup.

Reuses the public native save implementation in an isolated module;
the earlier used save claim and failed result remain unchanged and blocked.
"""
import json
from pathlib import Path

from no_keypad_install import isolated

ROOT = Path(__file__).resolve().parent
CLEANUP = ROOT/'private/storage-recovery-20261118'
PROOF = CLEANUP/'post-cleanup-20261118T152405069040Z.json'
PRIVATE = ROOT/'private/native-log-save-live-counters-20261119'
save = isolated('native_log_save.py', '_post_cleanup_native_save')
save.PRIVATE = PRIVATE
save.PLAN, save.CLAIM = PRIVATE/'plan.json', PRIVATE/'save-attempt.json'
save.SOURCES = tuple(sorted(set(save.SOURCES+('post_cleanup_log_save.py','test_post_cleanup_log_save.py','no_keypad_install.py'))))


def admit_cleanup(record):
    save.require(record['status']=='CLEANUP_TARGETS_ABSENT_AND_CURRENT_STORAGE_READ'
                 and record['removed_files_absent'] is True and record['close_verified'] is True,
                 'Verified cleanup observation required')
    s=record['storage']
    save.require(s['retval']==0 and s['total']==14246193 and s['used']<=9803859 and s['freeBlocks']>=4,
                 'Material storage recovery required before new save control')
    save.trace.admit_challenge(record['state'])


def main(argv=None):
    admit_cleanup(json.loads(PROOF.read_text()))
    return save.main(argv)


if __name__=='__main__':raise SystemExit(main())
