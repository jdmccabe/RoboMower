from pathlib import Path
from contextlib import contextmanager
import tempfile
import threading
import unittest
import urllib.request
import urllib.error
from unittest.mock import patch
from .onboard_store import OnboardStore,DeviceProfile,OnboardConflict,OnboardFull
from .onboard_protocol import decode_batch,verify_ack,encode_batch,encode_record,AuthenticationError
from .onboard_protocol import COUNTERS_UNCERTAIN
from .onboard_receiver import server,MEDIA_TYPE
from .test_onboard_protocol import packet,KEY,DEVICE,SESSION

class OnboardUploadTests(unittest.TestCase):
    def setUp(self):
        root=Path(__file__).resolve().parents[1]/'private/test-workspaces';root.mkdir(parents=True,exist_ok=True)
        self.temp=tempfile.TemporaryDirectory(dir=root);self.addCleanup(self.temp.cleanup)
        self.store=OnboardStore(Path(self.temp.name)/'onboard.sqlite3');self.profiles={DEVICE:DeviceProfile('fixture-mower',KEY)}

    def test_lost_ack_retransmission_and_process_restart_keep_one_copy(self):
        raw=packet();ack,first=self.store.accept(raw,self.profiles);self.assertEqual(first['new_records'],3)
        reopened=OnboardStore(self.store.path);again,result=reopened.accept(raw,self.profiles)
        self.assertEqual(again,ack);self.assertEqual(result,{'new_records':0,'duplicate_records':3})
        self.assertEqual(verify_ack(ack,decode_batch(raw,lambda d:KEY),KEY),3)
        self.assertEqual(reopened.summary('fixture-mower')['records'],3)

    def test_bad_auth_conflicting_record_and_mower_rebinding_cannot_modify_history(self):
        self.store.accept(packet(),self.profiles)
        bad=bytearray(packet());bad[-1]^=1
        with self.assertRaises(AuthenticationError):self.store.accept(bytes(bad),self.profiles)
        changed=encode_batch(DEVICE,SESSION,[encode_record(sequence=1,monotonic_ms=200,x_mm=999)],3,0,KEY)
        with self.assertRaises(OnboardConflict):self.store.accept(changed,self.profiles)
        with self.assertRaises(OnboardConflict):self.store.accept(packet(),{DEVICE:DeviceProfile('other',KEY)})
        self.assertEqual(self.store.summary('fixture-mower')['records'],3);self.assertEqual(self.store.summary('other')['records'],0)

    def test_gaps_clock_epochs_and_frame_independent_history_are_explicit(self):
        self.store.accept(packet(first=10,count=2),self.profiles)
        summary=self.store.summary('fixture-mower');self.assertEqual(summary['gaps'][0]['exclusive_end'],'000000000000000a')
        self.assertEqual(summary['unmapped_records'],2);self.assertFalse(summary['cutting_credit'])
        self.store.accept(packet(session=bytes(range(33,49))),self.profiles)
        self.assertEqual(self.store.summary('fixture-mower')['sessions'],2)

    def test_failed_commit_quota_and_cross_batch_clock_conflicts_emit_no_ack(self):
        limited=OnboardStore(self.store.path,max_records=3);limited.accept(packet(),self.profiles)
        with self.assertRaises(OnboardFull):limited.accept(packet(first=3,count=1),self.profiles)
        self.assertEqual(limited.summary('fixture-mower')['records'],3)
        self.assertEqual(limited.accept(packet(),self.profiles)[1]['duplicate_records'],3)
        wrong=encode_batch(DEVICE,SESSION,[encode_record(sequence=3,monotonic_ms=0)],4,0,KEY)
        with self.assertRaises(OnboardConflict):self.store.accept(wrong,self.profiles)

    def test_late_batches_fill_gaps_without_changing_acquisition_order(self):
        self.store.accept(packet(first=6,count=2),self.profiles)
        self.store.accept(packet(first=0,count=3),self.profiles)
        self.store.accept(packet(first=3,count=3),self.profiles)
        self.assertEqual(self.store.summary('fixture-mower')['gaps'],[])
        self.assertEqual([row['fields']['sequence'] for row in self.store.iterate('fixture-mower')],
            [f'{i:016x}' for i in range(8)])

    def test_unregistered_nonzero_frame_is_still_unmapped(self):
        raw=encode_batch(DEVICE,SESSION,[encode_record(sequence=0,frame_id=bytes(range(1,17)))],1,0,KEY)
        self.store.accept(raw,self.profiles)
        summary=self.store.summary('fixture-mower')
        self.assertEqual(summary['unmapped_records'],1)
        self.assertEqual(summary['frame_id_missing_records'],0)
        self.assertEqual(summary['mapped_records'],0)

    def test_duplicate_headers_do_not_grow_batch_provenance_without_new_records(self):
        raw=packet();batch=decode_batch(raw,lambda d:KEY)
        self.store.accept(raw,self.profiles)
        for nxt in range(4,24):
            changed=encode_batch(DEVICE,SESSION,batch.records,nxt,0,KEY)
            ack,result=self.store.accept(changed,self.profiles)
            self.assertEqual(result['new_records'],0)
            self.assertEqual(verify_ack(ack,decode_batch(changed,lambda d:KEY),KEY),3)
        with self.store.connect() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM onboard_batches').fetchone()[0],1)

    def test_gap_summary_is_bounded_and_reports_the_complete_gap_count(self):
        for first in range(1,404,2):self.store.accept(packet(first=first,count=1),self.profiles)
        summary=self.store.summary('fixture-mower')
        self.assertEqual(len(summary['gaps']),200)
        self.assertEqual(summary['gap_count'],202)
        self.assertTrue(summary['gaps_truncated'])

    def test_uncertain_reboot_counters_remain_visible_after_retry_and_reopen(self):
        batch=decode_batch(packet(),lambda d:KEY)
        raw=encode_batch(DEVICE,SESSION,batch.records,3,0,KEY,flags=COUNTERS_UNCERTAIN)
        self.store.accept(raw,self.profiles);self.store.accept(packet(),self.profiles)
        reopened=OnboardStore(self.store.path)
        self.assertEqual(reopened.summary('fixture-mower')['sessions_with_uncertain_source_counters'],1)
        self.assertTrue(next(reopened.iterate('fixture-mower'))['source_counters']['uncertainty_seen'])

    def test_injected_precommit_io_failure_rolls_back_records_and_emits_no_ack(self):
        original=self.store.connect
        @contextmanager
        def fail_commit():
            with original() as db:
                yield db
                raise OSError('synthetic commit failure')
        with patch.object(self.store,'connect',fail_commit):
            with self.assertRaises(OSError):self.store.accept(packet(),self.profiles)
        self.assertEqual(self.store.summary('fixture-mower')['records'],0)
        self.assertEqual(self.store.accept(packet(),self.profiles)[1]['new_records'],3)

    def test_tls_is_applied_by_a_bounded_worker_after_accept_not_on_the_listener(self):
        # Exercise worker placement only. This stub is not TLS interoperability.
        class ContextStub:
            calls=[]
            def wrap_socket(self,request,server_side):
                self.calls.append(threading.get_ident());return request
        context=ContextStub();host=server('127.0.0.1',0,self.store,self.profiles,tls_context=context)
        worker=None
        try:
            self.assertEqual(context.calls,[],'Wrapping the listening socket performs handshakes in the accept loop.')
            worker=threading.Thread(target=host.serve_forever,daemon=True);worker.start()
            with urllib.request.urlopen(f'http://127.0.0.1:{host.server_port}/health',timeout=3) as response:self.assertEqual(response.status,200)
            self.assertEqual(len(context.calls),1)
            self.assertNotEqual(context.calls[0],worker.ident)
        finally:
            if worker:host.shutdown();worker.join(3)
            host.server_close()

    def test_loopback_http_roundtrip_has_no_control_surface_and_lan_needs_tls(self):
        with self.assertRaises(ValueError):server('192.168.1.2',0,self.store,self.profiles)
        host=server('127.0.0.1',0,self.store,self.profiles);worker=threading.Thread(target=host.serve_forever,daemon=True);worker.start()
        try:
            url=f'http://127.0.0.1:{host.server_port}';raw=packet()
            request=urllib.request.Request(url+'/upload/v1',data=raw,headers={'Content-Type':MEDIA_TYPE})
            with urllib.request.urlopen(request,timeout=3) as response:ack=response.read()
            self.assertEqual(verify_ack(ack,decode_batch(raw,lambda d:KEY),KEY),3)
            for path in ('/commands','/firmware','/upload/v1?other=1'):
                with self.assertRaises(urllib.error.HTTPError) as error:urllib.request.urlopen(urllib.request.Request(url+path,data=raw,headers={'Content-Type':MEDIA_TYPE}),timeout=3)
                self.assertEqual(error.exception.code,404)
                error.exception.close()
        finally:host.shutdown();host.server_close();worker.join(3)

if __name__=='__main__':unittest.main()
