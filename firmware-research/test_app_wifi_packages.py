"""Authenticated fixed-package wire behavior with real framing and loopback peers."""
import json
import socket
import struct
import threading
import time
import unittest
from unittest.mock import Mock,patch

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding,rsa
from ble_status import frame
from wifi_link_probe import FrameStream,EXPECTED_VERSION
import test_owner_inert_upload as fixtures
import app_wifi_packages as transfer


class Peer:
    def __init__(self,wire,sock,key,fs,fault=None):
        self.wire,self.sock,self.key,self.fs=wire,sock,key,fs;self.fault=fault
        self.level=0;self.calls=[];self.errors=[];self.channel=0x80280201;self.challenge=b'C'*32

    def rpc(self,major,minor,data):
        self.calls.append((major,minor))
        if (major,minor)==(96,0):return 0,EXPECTED_VERSION.encode()+b'\0'
        if major==4698:return 0,struct.pack('<I',1 if self.fault=='wrong_serial' else 123456789)
        if major==4664:
            if minor==0:return 0,bytes([self.level])
            if minor==22:return 0,struct.pack('<4I',1,1,1,1)
            if minor==10:
                assert data==b'\2'
                return 0,struct.pack('<I',3 if self.fault=='wrong_key' else 2)+self.challenge
            if minor==11:
                self.key.public_key().verify(data,self.challenge,padding.PKCS1v15(),hashes.SHA256())
                if self.fault=='auth_refused':return 0,b'\0'
                self.level=2;return 0,b'\1'
            if minor==15:
                self.level=0
                if self.fault=='logout_lost':raise EOFError('Simulated lost logout response')
                return 0,b''
            raise AssertionError('Unexpected native authentication operation')
        assert self.level==2,'File operation before LAN authentication'
        if (major,minor)==(4826,5) and self.fault=='write-refused':return 5,b''
        return self.fs.rpc(major,minor,data)

    def serve(self):
        stream=FrameStream()
        try:
            with self.sock:
                self.sock.sendall(frame(0,b'\0'+struct.pack('<I',self.channel),0))
                while True:
                    chunk=self.sock.recv(4096)
                    if not chunk:return
                    for packet in stream.feed(chunk):
                        payload=packet[10:-2]
                        if packet[8]==0:
                            if payload[:1]==b'\1':continue
                            assert payload==b'\x08\1'
                            reply=frame(self.channel,b'\x09\1\1',0)
                        else:
                            assert packet[8]==1 and payload[0]==0
                            major,minor,size=struct.unpack_from('<HHH',payload,2)
                            assert len(payload)==8+size
                            code,body=self.rpc(major,minor,payload[8:])
                            reply=frame(self.channel,b'\1'+payload[1:2]+struct.pack('<HHBH',major,minor,code,len(body))+body)
                        self.sock.sendall(reply[:3]);self.sock.sendall(reply[3:])
        except EOFError:pass
        except BaseException as error:self.errors.append(error)


class PackageWireTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.key=rsa.generate_private_key(public_exponent=65537,key_size=2048)

    def run_round(self,mode='diagnostic',fault=None):
        left,right=socket.socketpair();left.settimeout(.2);right.settimeout(5)
        wire=transfer.PackageWire(left,Mock(),time.monotonic()+20,mode)
        names=list(wire.contents);fs=fixtures.Files()
        if fault=='exists':fs.files[names[0]]=bytearray(b'preserved')
        if fault in ('short-write','lost-close','disconnect'):fs.fault=fault
        peer=Peer(wire,right,self.key,fs,fault);thread=threading.Thread(target=peer.serve)
        report={};failure=None
        with patch.object(fixtures,'PAYLOAD_NAME',names[0]),patch.object(fixtures,'SIGNATURE_NAME',names[1]):
            thread.start()
            try:wire.upload(self.key,report)
            except Exception as error:failure=error
            finally:
                left.close();thread.join(timeout=8)
                self.assertFalse(thread.is_alive(),'Owned loopback peer did not finish')
        if peer.errors:raise peer.errors[0]
        return wire,peer,fs,report,failure

    def test_both_exact_signed_pairs_cross_real_fragmented_authenticated_frames(self):
        for mode in ('diagnostic','restore'):
            with self.subTest(mode=mode):
                wire,peer,fs,report,failure=self.run_round(mode)
                if failure:raise failure
                self.assertEqual({name:bytes(data) for name,data in fs.files.items()},dict(wire.contents))
                self.assertEqual(report['status'],'SIGNED_FILES_UPLOADED_INDEPENDENT_BLE_READBACK_PENDING')
                self.assertEqual(report['lan_login_level_verified'],2);self.assertEqual(report['lan_login_after_logout'],0)
                self.assertEqual(fs.handles,{})
                self.assertGreater(wire.total_requests,30);self.assertLess(wire.identity_channel.requests,30)
                self.assertNotIn((4826,4),peer.calls);self.assertFalse(report['installer_staged'] or report['reset_requested'])
                self.assertEqual(peer.calls.count((4664,11)),1);self.assertEqual(peer.calls.count((4664,15)),1)
                self.assertNotIn(peer.challenge.hex(),json.dumps(report))

    def test_wrong_identity_key_or_refused_login_performs_no_file_operation(self):
        for fault in ('wrong_serial','wrong_key','auth_refused'):
            with self.subTest(fault=fault):
                _,peer,fs,_,error=self.run_round(fault=fault)
                self.assertIsNotNone(error);self.assertEqual(fs.calls,[])
                if fault=='wrong_serial':self.assertNotIn((4664,10),peer.calls)
                if fault=='wrong_key':self.assertNotIn((4664,11),peer.calls)

    def test_existing_fixed_file_is_not_overwritten_or_removed(self):
        wire,peer,fs,_,error=self.run_round(fault='exists')
        self.assertIsNotNone(error);self.assertEqual(fs.writes,0)
        self.assertEqual(fs.files[next(iter(wire.contents))],b'preserved');self.assertNotIn((4826,7),peer.calls)

    def test_short_write_is_not_replayed_and_only_own_partial_file_is_removed(self):
        _,_,fs,report,error=self.run_round(fault='short-write')
        self.assertIsNotNone(error);self.assertEqual(fs.writes,1);self.assertEqual(fs.files,{})
        self.assertTrue(report['failure_files_removed_verified']);self.assertEqual(report['lan_login_after_logout'],0)
        diagnostic=report['transfer_diagnostics']
        self.assertEqual(diagnostic['storage']['free_blocks'],360)
        self.assertEqual(diagnostic['write_limit'],{'native_bytes':2018,'used_bytes':1800})
        self.assertEqual(diagnostic['last_write'],{'name':report['files'][0]['name'],'offset':0,
            'requested_bytes':1800,'response_received':True,'native_result':0,'reply_bytes':4,
            'returned_length':1799,'acknowledged':False})

    def test_lost_write_reply_keeps_unknown_outcome_without_payload_or_auth_bytes(self):
        _,_,_,report,error=self.run_round(fault='disconnect')
        self.assertIsNotNone(error)
        diagnostic=report['transfer_diagnostics']['last_write']
        self.assertFalse(diagnostic['response_received']);self.assertFalse(diagnostic['acknowledged'])
        self.assertIsNone(diagnostic['native_result']);self.assertIsNone(diagnostic['returned_length'])
        self.assertIsNone(diagnostic['reply_bytes']);self.assertEqual(diagnostic['offset'],0)
        self.assertNotIn('43434343434343434343434343434343',json.dumps(report))

    def test_native_write_refusal_keeps_code_and_width_without_inventing_written_bytes(self):
        _,_,fs,report,error=self.run_round(fault='write-refused')
        self.assertIsNotNone(error);self.assertEqual(fs.writes,0)
        receipt=report['transfer_diagnostics']['last_write']
        self.assertEqual(receipt['native_result'],5);self.assertEqual(receipt['reply_bytes'],0)
        self.assertIsNone(receipt['returned_length']);self.assertFalse(receipt['acknowledged'])
        self.assertTrue(report['failure_files_removed_verified']);self.assertEqual(fs.files,{})

    def test_lost_logout_is_not_replayed_or_reported_verified(self):
        _,peer,_,report,error=self.run_round(fault='logout_lost')
        self.assertIsNotNone(error);self.assertNotIn('lan_login_after_logout',report)
        self.assertEqual(peer.calls.count((4664,15)),1)

    def test_unsigned_wrong_scope_and_unowned_operations_send_nothing(self):
        conn=Mock();wire=transfer.PackageWire(conn,Mock(),time.monotonic()+5,'diagnostic');wire.channel=18;wire.handshake_done=True
        for major,minor,data in ((4842,1,b''),(4562,0,b''),(5296,4,b''),(4664,4,b'\0\0'),
                                  (4826,7,b'\0personal-map\0'),(4826,3,b'abcd')):
            with self.assertRaises(RuntimeError):wire.rpc(major,minor,data)
        wire.authenticated=True
        for major,minor,data in ((4842,1,b''),(4562,0,b''),(4826,7,b'\0'+next(iter(wire.paths))+b'\0'),
                                  (4826,2,b'\0\0\1\1\1'+next(iter(wire.paths))+b'\0')):
            with self.assertRaises(RuntimeError):wire.rpc(major,minor,data)
        with self.assertRaises(RuntimeError):wire.identity(4664,11,b's'*256)
        conn.sendall.assert_not_called()

    def test_consumed_round_and_read_only_provider_cannot_be_repurposed(self):
        wire,_,_,_,failure=self.run_round()
        if failure:raise failure
        with self.assertRaises(RuntimeError):wire.upload(self.key,{})
        with self.assertRaises(TypeError):wire.contents['another-file']=b'x'
        with self.assertRaises(RuntimeError):transfer.PackageWire(Mock(),Mock(),0,'arbitrary')


if __name__=='__main__':unittest.main(verbosity=2)
