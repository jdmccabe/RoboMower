"""Loopback PC-only native framed delivery through the dedicated listener."""
import socket
import json
import struct
import time
import unittest
from unittest.mock import patch
from . import collector_http as module
from .collector_link import FrameStream,frame
from .collector_store import CollectorStore
from .onboard_host import DATABASE
from . import test_collector_http as fixtures
from .test_collector_link import NativePeer,FileSource
from .test_collector_delivery import MID,SERIAL,native_file

class EventPeer(NativePeer):
    """Synthetic remote event immediately before the public version reply."""
    event_count=1
    malformed=False
    unknown_channel=False
    def sendall(self,data):
        before=len(self.operations)
        super().sendall(data)
        if len(self.operations)>before and self.operations[-1][0]==(96,0):
            remote=0x80280202 if self.unknown_channel else 0x80280201
            body=b'\2'+struct.pack('<HHH',123,4,1 if self.malformed else 0)
            for _ in range(self.event_count):self.queue.appendleft(frame(remote,body,1))

class DeadlineLink(module.FramedObservedDataLink):
    def __init__(self,*args,slow=True,**kwargs):
        super().__init__(*args,**kwargs);self.slow=slow;self.waits=[]
    def receive(self,deadline):
        remaining=deadline-time.monotonic()
        self.waits.append((self.last_operation,remaining))
        if self.slow and self.last_operation==[5826,1] and remaining<30:
            raise TimeoutError('Modeled30-second storage response exceeds receive budget')
        return super().receive(deadline)

class FramedDeliveryTests(unittest.TestCase):
    setUp=fixtures.HttpReceiverTests.setUp
    setup_plan=fixtures.HttpReceiverTests.setup_plan
    wait=fixtures.HttpReceiverTests.wait
    send=fixtures.HttpReceiverTests.send
    packet=fixtures.HttpReceiverTests.packet
    def listener(self):
        # Synthetic commissioning remains confined to this loopback fixture.
        with patch.object(module,'FRAMED_IMAGE_SHA',self.digest):
            return fixtures.HttpReceiverTests.listener(self)
    def connect(self,source,wrong_hash=None):
        peer=NativePeer(self.image,source);peer.ask_backend_registration=True;peer.wrong_hash=wrong_hash
        with socket.create_connection(('127.0.0.1',self.port),timeout=3) as connection:
            connection.settimeout(3);parser=FrameStream()
            for _ in range(4096):
                while peer.queue:
                    try:connection.sendall(peer.queue.popleft())
                    except (ConnectionAbortedError,ConnectionResetError):return peer
                if peer.closed:break
                try:incoming=connection.recv(4096)
                except (ConnectionAbortedError,ConnectionResetError):break
                if not incoming:break
                for packet in parser.feed(incoming):peer.sendall(packet)
            else:self.fail('Loopback peer exceeded its frame bound')
        return peer
    def source(self,key=None):
        return FileSource({12:native_file(),13:native_file(range(12,24))},
            device=self.profile.device,key=self.profile.secret if key is None else key)
    def test_unavailable_clock_does_not_block_durable_log_delivery(self):
        listener=self.listener();source=self.source()
        with patch.object(module.FramedObservedDataLink,'read_clock',side_effect=ValueError('unsupported')) as read:
            self.assertTrue(self.connect(source).closed)
            self.wait(lambda:listener.status()['native_completed']==1)
            self.assertEqual(listener.status()['session_samples'],24)
            self.assertEqual(listener.status()['clock_status'],'unavailable')
            self.assertTrue(self.connect(self.source()).closed)
            self.wait(lambda:listener.status()['native_completed']==2)
            self.assertEqual(read.call_count,1)
    def test_two_saved_files_and_pc_restart_keep_durable_duplicate_semantics(self):
        listener=self.listener();source=self.source()
        self.assertTrue(listener.status()['native_framed_enabled'])
        self.assertTrue(self.connect(source).closed);self.assertEqual(source.index,2)
        self.wait(lambda:listener.status()['native_completed']==1)
        self.assertEqual(listener.status()['session_samples'],24)
        self.assertEqual(listener.status()['last_native_diagnostic']['hash_replies'],128)
        self.assertTrue(listener.status()['last_native_diagnostic']['image_verified'])
        listener.close();restarted=self.new_listener();source=self.source()
        self.assertTrue(self.connect(source).closed)
        self.wait(lambda:restarted.status()['native_completed']==1)
        self.assertEqual(restarted.status()['session_samples'],0)
        self.assertEqual(restarted.status()['duplicate_files'],2)
        saved=CollectorStore(self.root/DATABASE).saved_logs(MID,SERIAL)
        self.assertEqual(len(saved['files']),2)
        self.assertFalse(restarted.status()['image_attested'])
    def new_listener(self):
        with patch.object(module,'FRAMED_IMAGE_SHA',self.digest):
            listener=module.CollectorHttpListener(self.root,protect=fixtures.protect)
            self.addCleanup(listener.close);listener.start()
        self.assertTrue(listener.ready.wait(2));return listener
    def test_version2_content_addressed_plan_restarts_and_delivers_without_changing_original_image(self):
        listener=self.listener();listener.close();original=(self.root/module.IMAGE).read_bytes()
        doc=json.loads((self.root/module.PLAN).read_bytes());doc['version']=2
        (self.root/('native-framed-image-'+self.digest+'.bin')).write_bytes(self.image)
        (self.root/module.PLAN).write_text(json.dumps(doc),encoding='utf-8')
        restarted=self.new_listener();self.assertTrue(self.connect(self.source()).closed)
        self.wait(lambda:restarted.status()['native_completed']==1)
        self.assertEqual(restarted.status()['session_samples'],24)
        self.assertEqual((self.root/module.IMAGE).read_bytes(),original)
    def test_version2_malformed_digest_cannot_select_a_path(self):
        listener=self.listener();listener.close();doc=json.loads((self.root/module.PLAN).read_bytes())
        doc.update(version=2,image_sha256='../outside');(self.root/module.PLAN).write_text(json.dumps(doc))
        restarted=self.new_listener();self.assertEqual(restarted.status()['state'],'blocked')
        self.assertFalse(restarted.status()['configured'])
    def test_new_client_exact_image_is_admitted_with_all_existing_hash_and_hmac_gates(self):
        with patch.object(module,'FRAMED_IMAGE_SHA','0'*64),patch.object(module,'FRAMED_CLIENT_IMAGE_SHA',self.digest):
            listener=fixtures.HttpReceiverTests.listener(self)
        self.assertTrue(listener.status()['native_framed_enabled'])
        peer=self.connect(self.source(),wrong_hash=0)
        self.wait(lambda:listener.status()['last_native_failure'] is not None)
        self.assertFalse(any(op[0] in ((4826,4),(4826,5)) for op in peer.operations))

    def test_idle_notification_image_is_admitted_without_weakening_hash_checks(self):
        with patch.object(module,'FRAMED_IMAGE_SHA','0'*64),patch.object(module,'FRAMED_CLIENT_IMAGE_SHA','f'*64),patch.object(module,'FRAMED_RECONNECT_IMAGE_SHA','e'*64),patch.object(module,'FRAMED_IDLE_IMAGE_SHA',self.digest):
            listener=fixtures.HttpReceiverTests.listener(self)
        self.assertTrue(listener.status()['native_framed_enabled'])
        peer=self.connect(self.source(),wrong_hash=0)
        self.wait(lambda:listener.status()['last_native_failure'] is not None)
        self.assertFalse(any(op[0] in ((4826,4),(4826,5)) for op in peer.operations))

    def test_empty_native_session_does_not_report_a_log_receipt(self):
        listener=self.listener()
        source=FileSource({},device=self.profile.device,key=self.profile.secret)
        self.assertTrue(self.connect(source).closed)
        self.wait(lambda:listener.status()['native_completed']==1)
        self.assertEqual(listener.status()['completed_connections'],1)
        self.assertIsNone(listener.status()['last_received_at'])
        self.assertEqual(listener.status()['session_files'],0)
        self.assertEqual(listener.status()['session_samples'],0)
    def test_remote_event_before_version_reply_does_not_abort_delivery(self):
        listener=self.listener();source=self.source()
        with patch(__name__+'.NativePeer',EventPeer):self.assertTrue(self.connect(source).closed)
        self.wait(lambda:listener.status()['native_completed']==1)
        self.assertEqual(source.index,2)
        self.assertEqual(listener.status()['session_samples'],24)
        self.assertEqual(listener.status()['last_native_diagnostic']['ignored_events'],1)
        self.assertEqual(listener.status()['last_native_diagnostic']['hash_replies'],128)
    def test_malformed_or_unknown_channel_event_cannot_be_a_reply(self):
        listener=self.listener()
        for malformed,unknown in ((True,False),(False,True)):
            with self.subTest(malformed=malformed,unknown=unknown):
                source=self.source()
                with patch.object(EventPeer,'malformed',malformed),patch.object(EventPeer,'unknown_channel',unknown),patch(__name__+'.NativePeer',EventPeer):
                    peer=self.connect(source)
                self.wait(lambda:listener.status()['last_native_failure'] is not None)
                self.assertEqual(source.index,0)
                self.assertFalse(any(op[0] in ((4826,4),(4826,5)) for op in peer.operations))
    def test_event_flood_stops_without_data_reads_or_ack(self):
        listener=self.listener();source=self.source()
        with patch.object(EventPeer,'event_count',13),patch(__name__+'.NativePeer',EventPeer):peer=self.connect(source)
        self.wait(lambda:listener.status()['last_native_failure'] is not None)
        self.assertEqual(source.index,0)
        self.assertFalse(any(op[0] in ((4826,4),(4826,5)) for op in peer.operations))
    def test_known_slow_hash_gets_storage_budget_without_relaxing_status_deadlines(self):
        peer=NativePeer(self.image,self.source())
        link=DeadlineLink(peer,seconds=120)
        link.handshake();link.verify(SERIAL,self.image)
        self.assertTrue(link.image_verified);self.assertEqual(link.hash_replies,128)
        self.assertTrue(all(29<wait<=60.1 for op,wait in link.waits if op==[5826,1]))
        self.assertTrue(all(0<wait<=5.1 for op,wait in link.waits if op in ([96,0],[4698,10],[4664,0])))
    def test_hash_wait_never_exceeds_total_session_budget_or_adds_requests(self):
        peer=NativePeer(self.image,self.source());link=DeadlineLink(peer,seconds=120,slow=False)
        link.handshake();link.deadline=time.monotonic()+2
        link.verify(SERIAL,self.image)
        self.assertTrue(all(wait<=2.1 for op,wait in link.waits if op==[5826,1]))
        before=len(peer.operations)
        with self.assertRaises(ValueError):link._rpc(5826,1,b'\1\1\0arbitrary\0')
        self.assertEqual(len(peer.operations),before)
    def test_long_session_honestly_refuses_backend_registration(self):
        listener=self.listener();source=self.source();peer=self.connect(source)
        self.assertTrue(peer.closed);self.assertTrue(peer.registration_refused)
        self.wait(lambda:listener.status()['native_completed']==1)
        self.assertEqual(listener.status()['last_native_diagnostic']['deferred_registrations'],0)
    def test_backlog_is_drained_in_bounded_sixtyfour_file_batches(self):
        listener=self.listener()
        source=FileSource({100+i:native_file(range(i*12,(i+1)*12)) for i in range(68)},
                          device=self.profile.device,key=self.profile.secret)
        self.assertTrue(self.connect(source).closed)
        self.assertEqual(source.index,64)
        self.wait(lambda:listener.status()['native_completed']==1)
        self.assertEqual(listener.status()['session_samples'],768)
        self.assertEqual(listener.status()['last_native_diagnostic']['hash_replies'],128)
        self.assertTrue(self.connect(source).closed)
        self.wait(lambda:listener.status()['native_completed']==2)
        self.assertEqual(source.index,68)
        self.assertEqual(listener.status()['session_samples'],816)
    def test_partial_batch_failure_keeps_first_commit_visible_and_second_unacked(self):
        listener=self.listener();source=self.source()
        raw=source.packets[1];source.packets[1]=raw[:-1]+bytes([raw[-1]^1])
        peer=self.connect(source)
        self.wait(lambda:listener.status()['last_native_failure'] is not None)
        self.assertEqual(source.index,1)
        self.assertEqual(listener.status()['session_files'],1)
        self.assertEqual(listener.status()['session_samples'],12)
        self.assertEqual(listener.status()['native_completed'],0)
        self.assertEqual(sum(op[0]==(4826,5) for op in peer.operations),1)
        self.assertEqual(len(CollectorStore(self.root/DATABASE).saved_logs(MID,SERIAL)['files']),1)
    def test_lost_ack_after_commit_is_resolved_by_duplicate_on_later_connection(self):
        listener=self.listener();source=self.source()
        with patch.object(module.FramedObservedDataLink,'acknowledge',side_effect=InterruptedError('Synthetic lost ACK')):
            self.connect(source)
        self.wait(lambda:listener.status()['last_native_failure'] is not None)
        self.assertEqual(source.index,0)
        self.assertEqual(listener.status()['session_files'],1)
        self.assertEqual(listener.status()['session_samples'],12)
        self.assertEqual(listener.status()['native_completed'],0)
        self.assertEqual(len(CollectorStore(self.root/DATABASE).saved_logs(MID,SERIAL)['files']),1)
        self.assertTrue(self.connect(source).closed)
        self.wait(lambda:listener.status()['native_completed']==1)
        self.assertEqual(source.index,2)
        self.assertEqual(listener.status()['duplicate_files'],1)
        self.assertEqual(listener.status()['session_files'],2)
        self.assertEqual(listener.status()['session_samples'],24)
        self.assertEqual(len(CollectorStore(self.root/DATABASE).saved_logs(MID,SERIAL)['files']),2)
    def test_broken_native_progress_observer_cannot_suppress_durable_acks(self):
        listener=self.listener();source=self.source()
        with patch.object(listener,'observe',side_effect=RuntimeError('Synthetic observer failure')):
            self.assertTrue(self.connect(source).closed)
        self.assertEqual(source.index,2)
        self.assertEqual(len(CollectorStore(self.root/DATABASE).saved_logs(MID,SERIAL)['files']),2)
    def test_wrong_full_image_refuses_before_custom_data_selectors(self):
        listener=self.listener();source=self.source();peer=self.connect(source,wrong_hash=0)
        self.wait(lambda:listener.status()['last_native_failure'] is not None)
        self.assertEqual(source.index,0)
        self.assertFalse(any(op[0] in ((4826,4),(4826,5)) for op in peer.operations))
        self.assertFalse(listener.status()['last_native_diagnostic']['image_verified'])
        self.assertEqual(CollectorStore(self.root/DATABASE).saved_logs(MID,SERIAL)['files'],[])
    def test_wrong_hmac_never_advances_cursor_or_imports(self):
        listener=self.listener();source=self.source(b'X'*32);peer=self.connect(source)
        self.wait(lambda:listener.status()['last_native_failure'] is not None)
        self.assertEqual(source.index,0)
        self.assertFalse(any(op[0]==(4826,5) for op in peer.operations))
        self.assertTrue(listener.status()['last_native_diagnostic']['image_verified'])
        self.assertEqual(CollectorStore(self.root/DATABASE).saved_logs(MID,SERIAL)['files'],[])
        self.assertNotIn(self.profile.secret.hex(),repr(listener.status()))
    def test_unqualified_image_keeps_framed_protocol_disabled(self):
        listener=fixtures.HttpReceiverTests.listener(self)
        self.assertFalse(listener.status()['native_framed_enabled'])
        self.assert_no_native_dispatch(listener,frame(0,b'\0'+(123).to_bytes(4,'little'),0))
    def test_local_hold_keeps_automatic_native_reads_disabled(self):
        (self.root/module.FRAMED_HOLD).write_text('Paused until charged.\n',encoding='utf-8')
        listener=self.listener()
        self.assertFalse(listener.status()['native_framed_enabled'])
        self.assert_no_native_dispatch(listener,frame(0,b'\0'+(123).to_bytes(4,'little'),0))
    def test_receive_diagnostics_are_bounded_and_omit_identifiers_and_contents(self):
        peer=NativePeer(self.image,self.source())
        link=module.FramedObservedDataLink(peer)
        link.handshake();link.verify(SERIAL,self.image)
        status=link.diagnostic()
        self.assertEqual(len(status['receive_trace']),16)
        self.assertEqual(status['last_receive']['operation'],[5826,1])
        self.assertTrue(status['last_receive']['on_main'])
        for row in status['receive_trace']:
            self.assertLessEqual(set(row),{'control','kind','bytes','operation','result','on_main','on_remote'})
        for value in ('channel','body','payload',str(link.channel),self.profile.secret.hex()):
            self.assertNotIn(value,repr(status['receive_trace']))
    def test_invalid_control_checksum_never_opens_native_session(self):
        listener=self.listener();raw=bytearray(frame(0,b'\0'+(123).to_bytes(4,'little'),0));raw[-2]^=1
        self.assert_no_native_dispatch(listener,bytes(raw))
    def assert_no_native_dispatch(self,listener,raw):
        with patch.object(module,'FramedObservedDataLink',side_effect=AssertionError('Unexpected dispatch')) as factory:
            with socket.create_connection(('127.0.0.1',self.port),timeout=3) as connection:
                connection.sendall(raw+b'\n');connection.recv(4096)
            self.wait(lambda:listener.status()['active_uploads']==0)
            factory.assert_not_called()
        self.assertEqual(listener.status()['native_sessions'],0)
    def test_wrong_peer_is_closed_before_native_protocol(self):
        self.setup_plan('127.0.0.2');listener=self.new_listener()
        with patch.object(module,'FramedObservedDataLink',side_effect=AssertionError('Foreign peer reached protocol')) as factory:
            with socket.create_connection(('127.0.0.1',self.port),timeout=3) as connection:
                connection.settimeout(3);self.assertEqual(connection.recv(1),b'')
            self.wait(lambda:listener.status()['rejected_peer_connections']==1)
            factory.assert_not_called()
        self.assertEqual(listener.status()['native_sessions'],0)
        self.assertEqual(CollectorStore(self.root/DATABASE).saved_logs(MID,SERIAL)['files'],[])
    def test_http_upload_still_uses_original_authenticated_path(self):
        listener=self.listener();status,ack=self.send(self.packet())
        self.assertEqual(status,200);self.assertEqual(len(ack),140)
        self.wait(lambda:listener.status()['session_samples']==12)
        self.assertEqual(listener.status()['native_sessions'],0)
    def test_service_stop_interrupts_a_native_session(self):
        listener=self.listener()
        with socket.create_connection(('127.0.0.1',self.port),timeout=3) as connection:
            connection.sendall(frame(0,b'\0'+(123).to_bytes(4,'little'),0))
            self.wait(lambda:listener.status()['native_sessions']==1)
            started=time.monotonic();listener.close();self.assertLess(time.monotonic()-started,3)
        self.assertEqual(CollectorStore(self.root/DATABASE).saved_logs(MID,SERIAL)['files'],[])

if __name__=='__main__':unittest.main(verbosity=2)
