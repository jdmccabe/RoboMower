"""Offline package-upload, stale-image and failure-cleanup checks."""
import socket
import struct
import threading
import time
import unittest

from ble_status import frame
from wifi_link_probe import FrameStream
from wifi_file_probe import Wire
from owner_inert_upload import (upload, bundle, approved_install, PAYLOAD_NAME, SIGNATURE_NAME,
                               IMAGE_SHA, PAYLOAD_SHA)


class Files:
    def __init__(self, fault=None):
        self.files, self.handles, self.listings, self.calls = {}, {}, {}, []
        self.serial, self.fault, self.disconnected, self.writes = 0, fault, False, 0
        if fault == 'exists':
            self.files[PAYLOAD_NAME] = bytearray(b'preserve existing file')

    def handle(self):
        self.serial += 1
        return struct.pack('<I', self.serial)

    def rpc(self, major, minor, data):
        self.calls.append((major, minor))
        if self.disconnected:
            raise EOFError('simulated disconnected peer')
        if major == 4956:
            assert minor == 0 and data == b'\0'
            return 0, struct.pack('<6Ii', 14_000_000, 1_600_000, 448, 360, 3200, 4000, 0)
        assert major == 4826
        if minor == 0: return 0, b'\1'
        if minor == 1: return 0, b'\1\0\0\0\0'
        if minor == 26: return 0, struct.pack('<I', 2018)
        if minor == 11:
            assert data[0] == 0 and data[-1] == 0
            h = self.handle(); self.listings[h] = data[1:-1].decode(); return 0, h
        if minor == 13:
            return (0, b'existing') if self.listings[data] in self.files else (1, b'')
        if minor == 12:
            del self.listings[data]; return 0, b''
        if minor == 2:
            flags, name = data[:5], data[5:-1].decode()
            assert name in (PAYLOAD_NAME, SIGNATURE_NAME) and data[-1] == 0
            if flags == b'\0\0\1\1\1':
                assert name not in self.files
                self.files[name] = bytearray()
            else:
                assert flags == b'\0\1\0\0\0' and name in self.files
            h = self.handle(); self.handles[h] = [name, 0]; return 0, h
        if minor == 3:
            del self.handles[data]
            if self.fault == 'lost-close':
                self.disconnected = True
                raise TimeoutError('simulated lost close reply')
            return 0, b''
        if minor in (4, 5):
            h, count = data[:4], int.from_bytes(data[4:8], 'little')
            name, offset = self.handles[h]
            if minor == 5:
                assert count == len(data) - 8 and count <= 1800
                self.files[name].extend(data[8:]); self.writes += 1
                if self.fault == 'disconnect':
                    self.disconnected = True
                    raise EOFError('simulated write disconnection')
                return 0, struct.pack('<I', count - 1 if self.fault == 'short-write' else count)
            part = bytes(self.files[name][offset:offset + count]); self.handles[h][1] += len(part)
            if self.fault == 'corrupt-signature' and name == SIGNATURE_NAME and part:
                part = bytes([part[0] ^ 1]) + part[1:]
            return 0, struct.pack('<I', len(part)) + part
        if minor == 7:
            name = data[1:-1].decode(); assert name in (PAYLOAD_NAME, SIGNATURE_NAME)
            del self.files[name]; return 0, b''
        raise AssertionError('Operation outside package file test')


class UploadTests(unittest.TestCase):
    def test_exact_package_is_uploaded_read_back_closed_and_retained(self):
        fs, report, contents = Files(), {}, bundle()
        upload(fs.rpc, contents, report, lambda: None)
        self.assertEqual({n:bytes(x) for n,x in fs.files.items()}, contents)
        self.assertEqual(set(report['retained_files']), set(contents))
        self.assertTrue(all(x['verified'] and x['closed'] for x in report['files']))
        self.assertEqual(report['files'][0]['readback_sha256'], PAYLOAD_SHA)
        self.assertEqual(fs.handles, {})
        self.assertFalse(report['installer_staged'] or report['reset_requested'])
        self.assertNotIn((4826, 7), fs.calls)

    def test_existing_file_preserved_before_any_write(self):
        fs, report = Files('exists'), {}
        with self.assertRaises(RuntimeError): upload(fs.rpc, bundle(), report, lambda: None)
        self.assertEqual(fs.files[PAYLOAD_NAME], b'preserve existing file')
        self.assertEqual(fs.writes, 0)
        self.assertNotIn((4826, 7), fs.calls)

    def test_short_write_is_not_replayed_and_partial_file_removed(self):
        fs, report = Files('short-write'), {}
        with self.assertRaises(RuntimeError): upload(fs.rpc, bundle(), report, lambda: None)
        self.assertEqual(fs.writes, 1)
        self.assertTrue(report['failure_cleanup_verified'])
        self.assertEqual(fs.files, {})

    def test_corrupt_second_file_removes_both_package_files(self):
        fs, report = Files('corrupt-signature'), {}
        with self.assertRaises(RuntimeError): upload(fs.rpc, bundle(), report, lambda: None)
        self.assertTrue(report['failure_cleanup_verified'])
        self.assertEqual(fs.files, {})
        self.assertEqual(report['retained_files'], [])

    def test_disconnect_does_not_claim_cleanup_or_success(self):
        for mode in ('disconnect', 'lost-close'):
            fs, report = Files(mode), {}
            with self.subTest(mode=mode), self.assertRaises((EOFError, TimeoutError)):
                upload(fs.rpc, bundle(), report, lambda: None)
            self.assertFalse(report['failure_cleanup_verified'])
            self.assertEqual(report['retained_files'], [])
            if mode == 'lost-close':
                # One original close; cleanup makes no attempt to close again.
                self.assertEqual(fs.calls.count((4826, 3)), 1)

    def test_changed_payload_is_refused_before_any_rpc(self):
        fs, contents = Files(), bundle(); contents[PAYLOAD_NAME] = b'changed'
        with self.assertRaises(RuntimeError): upload(fs.rpc, contents, {}, lambda: None)
        self.assertEqual(fs.calls, [])

    def test_old_image_and_missing_screen_confirmation_are_refused(self):
        good = {'status':'OWNER_AUTH_CANDIDATE_INSTALLED_SCREEN_CHECK_PENDING','native_exit_code':0,
                'owner_screen_normal':True,'verified_readbacks':{'candidate-before-boot.bin':IMAGE_SHA,'candidate-after-boot.bin':IMAGE_SHA}}
        approved_install(good)
        for changed in ({'status':'TRANSPORT_CANDIDATE_INSTALLED_SCREEN_CHECK_PENDING'},
                        {'owner_screen_normal':False}, {'verified_readbacks':{'candidate-after-boot.bin':IMAGE_SHA}}):
            with self.subTest(changed=changed), self.assertRaises(RuntimeError):
                approved_install(dict(good, **changed))

    def test_full_package_over_fragmented_socket(self):
        host, peer = socket.socketpair()
        fs, errors, report, channel = Files(), [], {}, 0x80280201
        class Recorder:
            def record(self, **event): pass
        def worker():
            stream = FrameStream()
            try:
                with peer:
                    peer.sendall(frame(0, b'\0' + struct.pack('<I', channel), 0))
                    while True:
                        chunk = peer.recv(4096)
                        if not chunk: return
                        for packet in stream.feed(chunk):
                            p = packet[10:-2]
                            if packet[8] == 0:
                                if p[:1] == b'\1': continue
                                assert p == b'\x08\1'; reply = frame(channel, b'\x09\1\1', 0)
                            else:
                                major, minor, size = struct.unpack('<HHH', p[2:8]); assert len(p) == size + 8
                                result, data = ((0, b'40.16_Main-App-P21NA_112.3\0') if major == 96
                                                else fs.rpc(major, minor, p[8:]))
                                reply = frame(channel, bytes((1,p[1])) + struct.pack('<HHBH',major,minor,result,len(data)) + data)
                            peer.sendall(reply[:5]); peer.sendall(reply[5:])
            except Exception as error: errors.append(error)
        thread = threading.Thread(target=worker); thread.start()
        try:
            host.settimeout(0.1); wire = Wire(host, Recorder(), time.monotonic() + 15)
            wire.handshake(); upload(wire.rpc, bundle(), report, wire.begin_cleanup)
            self.assertEqual(len(report['retained_files']), 2)
            self.assertLess(wire.requests, 255)
        finally:
            host.close(); thread.join(3)
        self.assertFalse(thread.is_alive()); self.assertEqual(errors, [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
