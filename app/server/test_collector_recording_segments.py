"""Recording resets stay distinct;within-segment conflicts and durable ACK gates remain."""
import gzip,sqlite3,tempfile,unittest
from contextlib import closing
from pathlib import Path
import cbor2
from .collector_decode import decode
from .collector_protocol import encode_file,decode_file,verify_ack
from .collector_store import CollectorProfile,CollectorStore
from .collector_runs import history
from .onboard_store import OnboardConflict,OnboardFull
from .test_collector_delivery import DEVICE,KEY,SERIAL,MID,native_file

def recorded(cycles=range(12),*,ms_base=400,st_base=100200,offset=1):
 doc=cbor2.loads(gzip.decompress(native_file(cycles,offset=offset)))
 for row in doc['recordings']:
  cycle=(row['ms']-1000)//5000;row['ms']=ms_base+cycle*5000;row['st']=st_base+cycle*5
 return gzip.compress(cbor2.dumps(doc),mtime=0)

class RecordingSegments(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.path=Path(self.temp.name)/'inbox.sqlite3'
  self.store=CollectorStore(self.path);self.profiles={DEVICE:CollectorProfile(MID,SERIAL,KEY)}
 def accept(self,number,raw,store=None):return (store or self.store).accept(encode_file(DEVICE,SERIAL,number,raw,KEY),self.profiles)
 def legacy(self):
  self.accept(10,native_file())
  with closing(sqlite3.connect(self.path)) as db, db:
   db.execute('ALTER TABLE collector_samples RENAME TO new_samples')
   db.execute('CREATE TABLE collector_samples(device BLOB NOT NULL,boot INTEGER NOT NULL,reset INTEGER NOT NULL,cycle INTEGER NOT NULL,received_at TEXT NOT NULL,file_digest BLOB NOT NULL,payload TEXT NOT NULL,PRIMARY KEY(device,boot,reset,cycle))')
   db.execute('INSERT INTO collector_samples SELECT device,boot,reset,cycle,received_at,file_digest,payload FROM new_samples')
   db.execute('DROP TABLE new_samples')
 def test_later_file_with_both_native_clock_and_cycle_reset_keeps_both_periods(self):
  self.accept(10,native_file());old=self.store.boot_window(MID,SERIAL)[1]
  ack,result=self.accept(11,recorded());self.assertEqual(result,dict(new_files=1,new_samples=12,duplicate_files=0))
  sessions,selected,rows=self.store.boot_window(MID,SERIAL);self.assertEqual(len(sessions),2)
  self.assertEqual(sessions[0]['recording_segment'],1);self.assertEqual(len(selected),64);self.assertNotEqual(selected,old)
  self.assertEqual(len(rows),12);self.assertEqual(rows[0][0]['ms_raw'],400)
  self.assertEqual(len(self.store.boot_window(MID,SERIAL,old)[2]),12)
  self.assertTrue(verify_ack(ack,decode_file(encode_file(DEVICE,SERIAL,11,recorded(),KEY),lambda _:KEY),KEY))
 def test_unproven_reset_and_ordinary_conflicting_values_are_still_rejected(self):
  self.accept(10,native_file())
  for number,raw in [(11,native_file(offset=1)),(11,recorded(st_base=100000)),(9,recorded()),(11,recorded(ms_base=100000))]:
   with self.subTest(number=number),self.assertRaises(OnboardConflict):self.accept(number,raw)
  self.assertEqual(len(self.store.saved_logs(MID,SERIAL)['files']),1)
 def test_lost_ack_reopen_and_alias_do_not_create_extra_segments(self):
  self.accept(10,native_file());first=self.accept(11,recorded())[0]
  reopened=CollectorStore(self.path);ack,result=self.accept(11,recorded(),reopened)
  self.assertEqual(ack,first);self.assertEqual(result,dict(new_files=0,new_samples=0,duplicate_files=1))
  self.assertEqual(self.accept(999,recorded(),reopened)[1]['new_samples'],0)
  self.assertEqual(len(reopened.boot_window(MID,SERIAL)[0]),2)
 def test_next_file_continues_the_new_period_and_history_does_not_join_old_ticks(self):
  self.accept(10,native_file());self.accept(11,recorded());self.accept(12,recorded(range(12,24)))
  data=history(self.store,MID,SERIAL,None)
  self.assertEqual(data['delivery']['samples_in_window'],24);self.assertEqual(data['boot_sessions'][0]['recording_segment'],1)
  self.assertEqual(data['boot_sampling']['clock_breaks'],0);self.assertEqual(data['boot_sampling']['cadence_pairs'],23)
 def test_legacy_migration_is_idempotent_preserves_raw_files_and_old_session_id(self):
  self.legacy();before=CollectorStore(self.path,readonly=True).saved_logs(MID,SERIAL);old=self.store.boot_window(MID,SERIAL)[1]
  migrated=CollectorStore(self.path);self.assertEqual(migrated.saved_logs(MID,SERIAL),before)
  self.assertEqual(migrated.boot_window(MID,SERIAL)[1],old);self.assertEqual(len(CollectorStore(self.path).boot_window(MID,SERIAL)[2]),12)
  self.assertEqual(self.accept(11,recorded(),migrated)[1]['new_samples'],12)
 def test_migration_failure_rolls_back_ddl_and_original_rows(self):
  self.legacy()
  class Broken(CollectorStore):
   @staticmethod
   def _samples_schema(db):CollectorStore._samples_schema(db);raise OSError('modeled migration failure')
  with self.assertRaises(OSError):Broken(self.path)
  with closing(sqlite3.connect(self.path)) as db, db:
   self.assertNotIn('epoch',[r[1] for r in db.execute('PRAGMA table_info(collector_samples)')]);self.assertEqual(db.execute('SELECT COUNT(*) FROM collector_samples').fetchone()[0],12)
   self.assertIsNone(db.execute("SELECT name FROM sqlite_master WHERE name='collector_samples_before_epochs'").fetchone())
 def test_quota_failure_rolls_back_the_new_segment_before_ack(self):
  self.accept(10,native_file());small=CollectorStore(self.path,max_samples=13)
  with self.assertRaises(OnboardFull):self.accept(11,recorded(),small)
  self.assertEqual(len(self.store.boot_window(MID,SERIAL)[0]),1);self.assertEqual(len(self.store.saved_logs(MID,SERIAL)['files']),1)
 def test_later_value_conflict_inside_new_segment_is_not_a_second_reset(self):
  self.accept(10,native_file());self.accept(11,recorded())
  with self.assertRaises(OnboardConflict):self.accept(12,recorded(offset=2))
  self.assertEqual(len(self.store.boot_window(MID,SERIAL)[0]),2)
if __name__=='__main__':unittest.main()
