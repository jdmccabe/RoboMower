"""Fixed obsolete diagnostic uploads only; preserve every restore and current pair."""
from hashlib import sha256
import json
from pathlib import Path
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.asymmetric import padding
import native_log_client_package as package
import native_log_client_release as release

base=package.isolated('owner_logging_storage_cleanup')
ARCHIVES=(
 ('private/logging-network-status-20261122/pair-01/diagnostic','cxu-0270f2485a8e3913'),
 ('private/logging-network-trace-20261124/pair-02/diagnostic','cxu-c9ee6e60a4c63eb4'),
 ('private/logging-socket-inventory-20261125/pair-03/diagnostic','cxu-607d56c8fa53b38a'),
 ('private/logging-http-native-20261128/pair-01/diagnostic','cxu-0a5660c7f968d015'))
PRIVATE=package.PRIVATE/'obsolete-diagnostics-01'
NAMES=frozenset(name+suffix for _,name in ARCHIVES for suffix in ('.bin','.sig'))
# The old diagnostic0270 is obsolete only after the complete B934 image proof.
# Its restore remains protected,as do every other old protected path and both
# current/new signed update/restore pairs. No arbitrary path can be supplied.
PROTECTED=(base.PROTECTED-NAMES)|frozenset(name+suffix for name in (
 'cxu-ef06f0cc53d53c86','cxu-3d5dc10c4962f015','cxu-a39087300a2cf6d7','cxu-0d7cbf92a8e61860') for suffix in ('.bin','.sig'))

def backups():
 doc=json.loads((PRIVATE/'local-backups.json').read_bytes());entries={r['name']:r for r in doc['files']}
 base.host.owner.require(len(doc['files'])==len(entries)==8 and set(entries)==NAMES and not NAMES&PROTECTED,'Exact eight obsolete diagnostic files only.')
 pub=base.PUBLIC.read_bytes();base.host.owner.require(sha256(pub).hexdigest()==doc['public_key_sha256']=='5747bb2fcb566f516684877bfc72d8a2a209936cb353862942ea0699739d0290','Existing owner public identity differs.')
 contents={}
 for name,row in entries.items():
  p=(package.ROOT.parent/row['backup']).resolve(strict=True)
  base.host.owner.require(p==(PRIVATE/'backups'/name).resolve(),'Fixed diagnostic archive required.')
  raw=p.read_bytes();base.host.owner.require(len(raw)==row['bytes'] and sha256(raw).hexdigest()==row['sha256'],'Diagnostic backup bytes differ.')
  contents[name]=raw
 key=serialization.load_der_public_key(pub)
 for _,name in ARCHIVES:key.verify(contents[name+'.sig'],contents[name+'.bin'],padding.PKCS1v15(),hashes.SHA256())
 return entries

base.PRIVATE,base.BACKUPS,base.PLAN=PRIVATE,PRIVATE/'local-backups.json',PRIVATE/'plan.json'
base.NAMES,base.PROTECTED,base.BASE_NAMES=NAMES,PROTECTED,tuple(name for _,name in ARCHIVES)
base.backups=backups;base.host.package=package
base.SOURCES=tuple(dict.fromkeys(base.SOURCES+('native_log_client_storage.py','test_native_log_client_storage.py','native_log_client_package.py')))
if __name__=='__main__':
 release.verify_release()
 raise SystemExit(base.main())
