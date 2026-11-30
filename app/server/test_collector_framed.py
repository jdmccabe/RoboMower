"""Loopback PC-only native framed delivery through the dedicated listener."""
import socket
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
                while peer.queue:connection.sendall(peer.queue.popleft())
                if peer.closed:break
                incoming=connection.recv(4096)
                if not incoming:break
                for packet in parser.feed(incoming):peer.sendall(packet)
            else:self.fail('Loopback peer exceeded its frame bound')
        return peer
    def source(self,key=None):
        return FileSource({12:native_file(),13:native_file(range(12,24))},
            device=self.profile.device,key=self.profile.secret if key is None else key)
    def test_two_saved_files_and_pc_restart_keep_durable_duplicate_semantics(self):
        listener=self.listener();source=self.source()
        self.assertTrue(listener.status()['native_framed_enabled'])
        self.assertTrue(self.connect(source).closed);self.assertEqual(source.index,1)
        self.assertTrue(self.connect(source).closed);self.assertEqual(source.index,2)
        self.wait(lambda:listener.status()['native_completed']==2)
        self.assertEqual(listener.status()['session_samples'],24)
        self.assertEqual(listener.status()['last_native_diagnostic']['hash_replies'],128)
        self.assertTrue(listener.status()['last_native_diagnostic']['image_verified'])
        listener.close();restarted=self.new_listener();source=self.source()
        self.assertTrue(self.connect(source).closed);self.assertTrue(self.connect(source).closed)
        self.wait(lambda:restarted.status()['native_completed']==2)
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
    def test_empty_native_session_does_not_report_a_log_receipt(self):
        listener=self.listener()
        source=FileSource({},device=self.profile.device,key=self.profile.secret)
        self.assertTrue(self.connect(source).closed)
        self.wait(lambda:listener.status()['native_completed']==1)
        self.assertEqual(listener.status()['completed_connections'],1)
        self.assertIsNone(listener.status()['last_received_at'])
        self.assertEqual(listener.status()['session_files'],0)
        self.assertEqual(listener.status()['session_samples'],0)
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
