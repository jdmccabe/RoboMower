import json,struct,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import native_log_reconnect_form_keepalive as k
from test_owner_logging_storage_cleanup import packet

class HandoffTests(unittest.TestCase):
 def handoff(self):
  calls=[];x=k.Handoff(lambda pin:calls.append('launched'));x.ready.set();return x,calls
 def test_confirmed_closed_and_released_before_single_launch(self):
  x,calls=self.handoff();x.closed=True;x.finished.set();x.execute('0000')
  self.assertTrue(x.stop.is_set());self.assertEqual(calls,['launched'])
  with patch.object(k.h.update.form,'save_state'):x.execute('0000')
  self.assertEqual(calls,['launched'])
 def test_uncertain_close_or_keeper_failure_never_launches(self):
  for closed,error in [(False,None),(True,'TimeoutError')]:
   x,calls=self.handoff();x.closed=closed;x.error=error;x.finished.set()
   with patch.object(k.h.update.form,'save_state'):x.execute('0000')
   self.assertEqual(calls,[])
 def test_unreleased_lease_or_missing_readiness_never_launches(self):
  x,calls=self.handoff();x.closed=True
  with patch.object(x.finished,'wait',return_value=False),patch.object(k.h.update.form,'save_state'):x.execute('0000')
  self.assertEqual(calls,[])
  x,calls=self.handoff();x.ready.clear();x.finished.set()
  with patch.object(k.h.update.form,'save_state'):x.execute('0000')
  self.assertEqual(calls,[])
 def test_missing_current_source_seal_prevents_installation(self):
  import tempfile
  from pathlib import Path
  with tempfile.TemporaryDirectory() as tmp,patch.object(k.h.release.release,'QUALIFICATION',Path(tmp)/'missing.json'):
   with self.assertRaises(FileNotFoundError):k.h.release.verify_release()
 def test_storage_gate_is_not_relaxed(self):
  for free in (0,2,3):
   with self.assertRaises(RuntimeError):k.capacity(struct.pack('<6Ii',14246193,9314097,448,free,18371,9596,0))
  self.assertEqual(k.capacity(struct.pack('<6Ii',14246193,9314097,448,4,18371,9596,0))['free_blocks'],4)
 def session(self):
  client=SimpleNamespace(services=SimpleNamespace(get_characteristic=lambda _:SimpleNamespace(properties=['write'])))
  x=k.PublicSession(client);x.channel=7;x.identity_verified=x.image_verified=True;return x
 def test_keeper_cannot_login_write_stage_restart_or_move(self):
  for op,data in [((4664,4),b'\0\0'),((4826,7),b'\0name\0'),((4842,1),bytes(196)),((5130,8),b'\3'),((4736,2),b'\0')]:
   with self.subTest(op=op),self.assertRaises(RuntimeError):self.session().prepare_request(packet(op,data))
 def test_fixed_capacity_requires_identity_and_complete_image(self):
  x=self.session();x.image_verified=False
  with self.assertRaises(RuntimeError):x.prepare_request(packet((4956,0),b'\0'))
  x.image_verified=True;x.prepare_request(packet((4956,0),b'\0'))
  with self.assertRaises(RuntimeError):x.prepare_request(packet((4956,0),b'\1'))
if __name__=='__main__':unittest.main()
