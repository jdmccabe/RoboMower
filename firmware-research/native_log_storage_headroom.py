"""Fixed archived obsolete packages only; preserve current and next recovery pairs.

Default is offline. Uses the existing public cleanup guards and owner signatures.
No authentication, firmware, settings, logs, map, restart, motion or manual GC.
"""
import json,sys
from pathlib import Path
from hashlib import sha256
import native_log_reconnect_host as h
core=h.package.isolated('owner_logging_storage_cleanup')
core.host=h.host
core.PRIVATE=h.package.PRIVATE/'field-consolidated-20261203-01/headroom-cleanup-01'
core.BACKUPS,core.PLAN=(core.PRIVATE/n for n in ('local-backups.json','plan.json'))
core.BASE_NAMES=('cxu-0eb7b884c89bd0b5', 'cxu-3a19b0eb9fb93d5e', 'cxu-3d5dc10c4962f015', 'cxu-57e571f2d5f9b4a6', 'cxu-5f8677056d2eedfa', 'cxu-62db3403f362b1db', 'cxu-69b13d055b02f984', 'cxu-7d96503543ee1f28')
core.NAMES=frozenset(n+s for n in core.BASE_NAMES for s in ('.bin','.sig'))
core.PROTECTED=frozenset(('cxu-0270f2485a8e3913.bin', 'cxu-0270f2485a8e3913.sig', 'cxu-0d7cbf92a8e61860.bin', 'cxu-0d7cbf92a8e61860.sig', 'cxu-1574e4b21a439058.bin', 'cxu-1574e4b21a439058.sig', 'cxu-6cf3ac34903ce58c.bin', 'cxu-6cf3ac34903ce58c.sig', 'cxu-a39087300a2cf6d7.bin', 'cxu-a39087300a2cf6d7.sig', 'cxu-b02c43fd088db45b.bin', 'cxu-b02c43fd088db45b.sig', 'cxu-b1a42aeca3a74e3b.bin', 'cxu-b1a42aeca3a74e3b.sig', 'cxu-bf74fa531cf04c04.bin', 'cxu-bf74fa531cf04c04.sig', 'cxu-dd753bdd36455597.bin', 'cxu-dd753bdd36455597.sig', 'cxu-dfe070c9a6fcbfeb.bin', 'cxu-f5e7c0843826a73f.bin', 'cxu-f5e7c0843826a73f.sig', 'cxu-fc6d965737359c87.bin', 'cxu-fc6d965737359c87.sig'))
core.SOURCES=core.SOURCES+('native_log_storage_headroom.py','test_native_log_storage_headroom.py')

def qualified():
 h.release.verify_release()
 record=json.loads((core.PRIVATE/'qualification.json').read_bytes())
 h.package.require(record['status']=='FIXED_HEADROOM_CLEANUP_OFFLINE_QUALIFIED' and record['source_sha256']==core.preparation()['sources'],
                   'Exact fixed cleanup qualification required.')
 raw=(core.PRIVATE/'tests.txt').read_bytes();text=raw.decode('utf-8').replace('\r','')
 h.package.require(sha256(raw).hexdigest()==record['proof_sha256'] and '\nOK\n' in text and 'FAILED' not in text and 'skipped=' not in text,
                   'Passed current-source cleanup tests required.')
 return record
if __name__=='__main__':
 qualified();raise SystemExit(core.main())
