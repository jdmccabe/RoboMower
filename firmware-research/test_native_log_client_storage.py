import asyncio,json,time,unittest
from pathlib import Path
from unittest.mock import patch
import native_log_client_storage as h
from test_owner_logging_storage_cleanup import Peer,packet
from ble_status import frame

def state():return dict(battery=80,state=5,error=0,driver=0,power=1,fota=1,connection=0,auto_fota=0,apply=0,pin_required=1,ready=1,level=0)
def session(peer=None):
 peer=peer or Peer(entries=h.backups());s=h.base.CleanupSession(peer,h.backups());peer.session=s
 s.channel=7;s.identity_verified=s.image_verified=True;return s
class Storage(unittest.TestCase):
 def test_exact_signed_archives_exclude_all_current_and_restore_paths(self):
  entries=h.backups();self.assertEqual(len(entries),8);self.assertEqual(sum(r['bytes'] for r in entries.values()),1065984)
  self.assertFalse(set(entries)&h.PROTECTED);h.release.verify_release()
 def test_no_general_delete_setting_format_restart_or_login(self):
  requests=[((4826,7),b'\0Configs/map.jbor\0'),((4826,14),b'\0'),((4956,1),b'\0'),((4664,4),b'\0\0'),(h.base.host.owner.CYCLE,b'\3')]
  requests += [((4826,7),b'\0'+n.encode()+b'\0') for n in h.PROTECTED]
  for op,data in requests:
   with self.subTest(op=op,data=data),self.assertRaises(RuntimeError):session().prepare_request(packet(op,data))
 def test_every_remote_hash_and_current_stationary_gate_required(self):
  s=session();name=sorted(h.NAMES)[0]
  for verified in [set(),h.NAMES-{name}]:
   s.verified=verified
   with self.assertRaises(RuntimeError):s.arm_remove(name,state())
  s.verified=h.NAMES
  for k,v in [('battery',24),('driver',1),('state',6),('level',1),('error',1)]:
   with self.subTest(k=k),self.assertRaises(RuntimeError):s.arm_remove(name,dict(state(),**{k:v}))
  s.image_verified=False
  with self.assertRaises(RuntimeError):s.arm_remove(name,state())
 def test_remote_hash_mismatch_prevents_remove(self):
  entries=h.backups();name=sorted(h.NAMES)[0];bad={n:dict(r) for n,r in entries.items()};bad[name]['sha256']='00'*32
  peer=Peer(entries=bad);s=session(peer)
  with self.assertRaises(RuntimeError):asyncio.run(s.verify_file(name))
  self.assertNotIn(name,s.verified);self.assertFalse(any(op==(4826,7) for op,_ in peer.calls))
 def test_uncertain_remove_is_not_replayed(self):
  s=session(Peer(fail=True));name=sorted(h.NAMES)[0];s.verified=h.NAMES;s.arm_remove(name,state())
  with self.assertRaises(TimeoutError):asyncio.run(s.raw((4826,7),b'\0'+name.encode()+b'\0'))
  self.assertIn(name,s.removed)
  with self.assertRaises(RuntimeError):s.arm_remove(name,state())
 def test_fixed_backup_hash_drift_fails_before_hardware(self):
  path=h.PRIVATE/'local-backups.json';doc=json.loads(path.read_bytes());doc['files'][0]['sha256']='00'*32
  original=Path.read_bytes
  with patch.object(Path,'read_bytes',lambda p:json.dumps(doc).encode() if p==path else original(p)):
   with self.assertRaises(RuntimeError):h.backups()
if __name__=='__main__':unittest.main()
