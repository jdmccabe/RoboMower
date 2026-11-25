"""One fixed backed-up16-file cache cleanup; default remains offline.

Preserve the current C1 and accepted worker pairs. No auth, firmware, map,
settings, reset, motion, filesystem formatting or manual garbage collection.
"""
import inspect
import json
import struct

from no_keypad_install import isolated
from record_json import save

core=isolated('cleanup_owner_packages.py','_owner_cache_headroom_rescue')
core.PRIVATE=core.read.ROOT/'private/owner-cache-headroom-20261119'
core.PLAN,core.BACKUPS=(core.PRIVATE/n for n in ('plan.json','local-backups.json'))
core.BASE_NAMES=('cxu-0b005250a517f0a0','cxu-289fe276b07295ec','cxu-36b66cd6ea2d8da5','cxu-393f877cca84ab8f',
                 'cxu-4a22ff393eca81a2','cxu-50f28a9ae093c5e5','cxu-5289173a6c851c5b','cxu-5e3e38fc6e314f97')
core.NAMES=frozenset(n+suffix for n in core.BASE_NAMES for suffix in ('.bin','.sig'))
PROTECTED=frozenset(n+suffix for n in ('cxu-bf74fa531cf04c04','cxu-dd753bdd36455597',
                                     'cxu-f5e7c0843826a73f','cxu-fc6d965737359c87') for suffix in ('.bin','.sig'))
core.SOURCES=tuple(sorted(set(core.SOURCES+('owner_cache_cleanup.py','test_owner_cache_cleanup.py','record_json.py','test_record_json.py','no_keypad_install.py'))))
source=inspect.getsource(core.backups)
anchor='== 8 and set(entries)'
core.require(source.count(anchor)==1,'Exact original backup-count gate required')
exec(compile(source.replace(anchor,'== 16 and set(entries)'),str(core.read.ROOT/'cleanup_owner_packages.py')+'[fixed16backups]','exec'),core.__dict__)
backups=core.backups


def protected_backups():
    entries=backups();manifest=json.loads(core.BACKUPS.read_text())
    core.require(manifest['selected_packages']==8 and set(manifest['protected_current_files'])==PROTECTED
                 and not core.NAMES.intersection(PROTECTED),
                 'Eight fixed obsolete pairs must exclude the eight current source files')
    return entries


core.backups=protected_backups
parent=core.CleanupSession


class CacheSession(parent):
    def reply_window(self,request):
        operation=struct.unpack_from('<HH',request,12) if request[8]==1 and len(request)>=20 else None
        return 60 if operation is not None and operation[0] in (4826,4956,5826) else super().reply_window(request)


core.CleanupSession=CacheSession
core.trace.save=save
main_source=inspect.getsource(core.main)
core.require(main_source.count('timeout=180')==1,'Exact old whole-cleanup bound required')
exec(compile(main_source.replace('timeout=180','timeout=600'),str(core.read.ROOT/'cleanup_owner_packages.py')+'[bounded-storage-waits]','exec'),core.__dict__)


if __name__=='__main__':raise SystemExit(core.main())
