"""Loopback-only automatic receiver commissioning, delivery and PC restart."""
from hashlib import sha256
from pathlib import Path
import socket
import struct
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import zlib

from . import collector_runtime as module
from .collector_link import FrameStream
from .collector_runtime import CollectorListener, commission, load_plan
from .collector_store import CollectorStore
from .onboard_host import DATABASE, configure_native, read_profile
from .test_collector_delivery import MID, SERIAL, native_file
from .test_collector_link import NativePeer, FileSource


def protect(raw, decrypt=False):
    return raw  # Synthetic PC vault; never used for owner credentials.


class CollectorListenerTests(unittest.TestCase):
    def setUp(self):
        private = Path(__file__).resolve().parents[1] / 'private/test-workspaces'
        private.mkdir(parents=True, exist_ok=True)
        folder = tempfile.TemporaryDirectory(dir=private)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        with socket.socket() as probe:
            probe.bind(('127.0.0.1', 0))
            self.port = probe.getsockname()[1]
        configure_native(self.root, MID, SERIAL, '127.0.0.1', self.port, protect)
        self.profile = read_profile(self.root, protect)
        image = bytearray(0x200000)
        record = struct.pack('<III16s32s', 0x31444D52, 1, SERIAL, self.profile.device, self.profile.secret)
        image[0x1F0400:0x1F0440] = record + struct.pack('<I', zlib.crc32(record))
        for offset, command, handler in ((0x24EB4, 4, 0x081F0801), (0x24EC0, 5, 0x081F0841)):
            struct.pack_into('<HH', image, offset-4, 4826, command)
            struct.pack_into('<I', image, offset, handler)
        self.image = bytes(image)  # Synthetic, uninstalled image; not flash-qualified.

    def commissioned(self):
        commission(self.root, self.image, sha256(self.image).hexdigest(), '127.0.0.1', protect=protect)
        listener = CollectorListener(self.root, protect=protect)
        self.addCleanup(listener.close)
        listener.start()
        self.assertTrue(listener.ready.wait(2))
        self.assertEqual(listener.status()['state'], 'waiting')
        return listener

    def connect(self, source):
        peer = NativePeer(self.image, source)
        peer.ask_backend_registration = True
        with socket.create_connection(('127.0.0.1', self.port), timeout=3) as connection:
            connection.settimeout(3)
            parser = FrameStream()
            for _ in range(4096):
                while peer.queue:
                    connection.sendall(peer.queue.popleft())
                if peer.closed:
                    break
                incoming = connection.recv(4096)
                self.assertTrue(incoming)
                for packet in parser.feed(incoming):
                    peer.sendall(packet)
            else:
                self.fail('Loopback peer exhausted its frame bound')
        return peer

    def completed(self, listener, files):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            if listener.status()['session_files'] == files:
                return
            threading.Event().wait(0.01)
        self.fail(listener.status())

    def test_uncommissioned_service_has_no_listener_or_device_access(self):
        with patch.object(module.socket, 'socket') as factory:
            listener = CollectorListener(self.root, protect=protect)
            listener.start()
            listener.close()
        factory.assert_not_called()
        self.assertEqual(listener.status()['state'], 'unconfigured')
        self.assertFalse((self.root / DATABASE).exists())

    def test_automatic_native_delivery_and_pc_receiver_restart_preserve_imports(self):
        listener = self.commissioned()
        files = {12: native_file(), 13: native_file(range(12, 24))}
        source = FileSource(files, device=self.profile.device, key=self.profile.secret)
        self.assertTrue(self.connect(source).closed)
        self.completed(listener, 1)
        self.assertEqual(source.index, 1)
        self.assertTrue(self.connect(source).closed)
        self.completed(listener, 2)
        self.assertEqual(listener.status()['session_samples'], 24)
        self.assertEqual(listener.status()['connections'],2)
        self.assertEqual(listener.status()['completed_connections'],2)
        self.assertEqual(listener.status()['last_session_files'],1)
        self.assertFalse(listener.status()['last_session_empty'])
        self.assertIsNotNone(listener.status()['last_source_status'])
        self.assertEqual(listener.status()['last_session_diagnostic']['phase'],'completed')
        self.assertTrue(listener.status()['last_session_diagnostic']['image_verified'])
        self.assertEqual(listener.status()['last_session_diagnostic']['hash_replies'],128)
        self.assertIsNotNone(listener.status()['last_received_at'])
        self.assertFalse(listener.status('another-mower')['configured'])
        listener.close()
        self.assertFalse(listener.thread.is_alive())
        restarted = CollectorListener(self.root, protect=protect)
        self.addCleanup(restarted.close)
        restarted.start()
        self.assertEqual(restarted.status()['state'], 'waiting')
        replay = FileSource(files, device=self.profile.device, key=self.profile.secret)
        self.connect(replay)
        self.completed(restarted, 1)
        self.connect(replay)
        self.completed(restarted, 2)
        self.assertEqual(restarted.status()['session_samples'], 0)
        store = CollectorStore(self.root / DATABASE)
        self.assertEqual(store.boot_window(MID, SERIAL)[0][0]['samples'], 24)
        self.assertEqual(len(store.saved_logs(MID, SERIAL)['files']), 2)

    def test_changed_image_and_incorrect_provision_refuse_before_listening(self):
        changed = bytearray(self.image)
        changed[0x1F040C] ^= 1
        with self.assertRaisesRegex(ValueError, 'different receiver'):
            commission(self.root, bytes(changed), sha256(changed).hexdigest(), '127.0.0.1', protect=protect)
        self.assertFalse((self.root / module.IMAGE).exists())
        listener = self.commissioned()
        listener.close()
        path = self.root / module.IMAGE
        path.write_bytes(self.image[:-1] + b'\1')
        with patch.object(module.socket, 'socket') as factory:
            blocked = CollectorListener(self.root, protect=protect)
            blocked.start()
        factory.assert_not_called()
        self.assertEqual(blocked.status()['state'], 'blocked')
        self.assertNotIn(self.profile.secret.hex(), repr(blocked.status()))

    def test_setup_is_exclusive_and_bounded(self):
        self.commissioned()
        plan = (self.root / module.PLAN).read_bytes()
        with self.assertRaisesRegex(ValueError, 'already commissioned'):
            commission(self.root, self.image, sha256(self.image).hexdigest(), '127.0.0.1', protect=protect)
        self.assertEqual((self.root / module.PLAN).read_bytes(), plan)
        (self.root / module.PLAN).write_bytes(b'x' * 2049)
        with self.assertRaisesRegex(ValueError, 'bounds'):
            load_plan(self.root, protect=protect)

    def test_interrupted_session_reports_progress_without_exception_payload(self):
        listener=self.commissioned()
        with patch.object(module,'deliver',side_effect=ValueError('PRIVATE_PAYLOAD_SENTINEL')):
            with socket.create_connection(('127.0.0.1',self.port),timeout=3):
                deadline=time.monotonic()+3
                while not listener.status()['last_failure'] and time.monotonic()<deadline:
                    threading.Event().wait(.01)
        failure=listener.status()['last_failure']
        self.assertIsNotNone(failure)
        self.assertEqual(failure['error_type'],'ValueError')
        self.assertEqual(failure['progress']['phase'],'created')
        self.assertNotIn('PRIVATE_PAYLOAD_SENTINEL',repr(listener.status()))

    def test_unexpected_peer_is_counted_and_closed_before_any_protocol_or_file_work(self):
        commission(self.root,self.image,sha256(self.image).hexdigest(),'127.0.0.2',protect=protect)
        listener=CollectorListener(self.root,protect=protect);self.addCleanup(listener.close)
        with patch.object(module,'ObservedDataLink',side_effect=AssertionError('Unexpected peer reached protocol')):
            listener.start();self.assertTrue(listener.ready.wait(2))
            with socket.create_connection(('127.0.0.1',self.port),timeout=3) as connection:
                connection.settimeout(3);self.assertEqual(connection.recv(1),b'')
            status=listener.status()
        self.assertEqual(status['rejected_peer_connections'],1)
        self.assertIsNotNone(status['last_rejected_peer_at'])
        self.assertEqual((status['connections'],status['session_files'],status['session_samples']),(0,0,0))
        self.assertEqual(status['state'],'waiting')
        self.assertNotIn('127.0.0.1',repr(status))


if __name__ == '__main__':
    unittest.main()
