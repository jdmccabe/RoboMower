"""New cached-radio experiment after verified cache recovery and listing waits."""
import json
from no_keypad_install import isolated

scope=isolated('waited_cached_radio_install.py','_radio_after_cache_recovery')
host=scope.host
host.PRIVATE=host.ROOT/'private/post-cleanup-radio-install-20261119'
host.PLAN=host.PRIVATE/'plan.json'
previous_sources=host.sources
host.sources=lambda:tuple(sorted(set(previous_sources())|{'post_cleanup_radio_install.py','test_post_cleanup_radio_install.py'}))
previous_preparation=host.preparation
RECOVERY=host.ROOT.parent/'docs/verification/owner-cache-headroom-live-2026-11-19.json'


def preparation():
    previous_preparation()
    recovery=json.loads(RECOVERY.read_text())
    host.require(recovery['status']=='SIXTEEN_OBSOLETE_SIGNED_CACHE_FILES_REMOVED_AND_ABSENCE_VERIFIED'
                 and recovery['removed_files_absent'] and recovery['protected_current_files_present']
                 and recovery['used_bytes_recovered']==2153736,'Verified changed storage state required')
    # This is provenance for the changed experiment, not an upload threshold.
    from storage_reply_wait import deadline
    host.require(all(deadline((4826,n))==60 for n in (0,1,2,3,4,11,12,13))
                 and deadline((4956,0))==60,'Every filesystem read must have the bounded storage wait')


host.preparation=preparation

if __name__=='__main__':raise SystemExit(host.main())
