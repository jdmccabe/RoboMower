"""Offline file transport, activation interlock and acceptance fault checks."""
import asyncio
import json
from pathlib import Path
import socket
import struct
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from ble_status import frame
from wifi_link_probe import FrameStream
from wifi_file_probe import Wire
import ram_worker_package as package
import ram_worker_upload as upload
import ram_flash_host as host

class Files:
    def __init__(self, fault=None):
        self.files, self.handles, self.listings, self.calls = {}, {}, {}, []
        self.serial, self.fault, self.writes = 0, fault, 0
        if fault == 'exists': self.files[next(iter(upload.files()))] = bytearray(b'preserve')
    def handle(self):
        self.serial += 1; return struct.pack('<I',self.serial)
    def rpc(self, major, minor, data):
        self.calls.append((major,minor))
        if major == 4956:
            assert minor == 0 and data == b'\0'
            return 0, struct.pack('<6Ii',14_000_000,1_600_000,448,360,3200,4000,0)
        assert major == 4826
        if minor == 0: return 0,b'\1'
        if minor == 1: return 0,b'\1\0\0\0\0'
        if minor == 26: return 0,struct.pack('<I',2018)
        if minor == 11:
            h=self.handle(); self.listings[h]=data[1:-1].decode(); return 0,h
        if minor == 13: return (0,b'exists') if self.listings[data] in self.files else (1,b'')
        if minor == 12: del self.listings[data]; return 0,b''
        if minor == 2:
            flags,name=data[:5],data[5:-1].decode(); assert name in upload.files()
            if flags == b'\0\0\1\1\1':
                assert name not in self.files; self.files[name]=bytearray()
            else: assert flags == b'\0\1\0\0\0' and name in self.files
            h=self.handle(); self.handles[h]=[name,0]; return 0,h
        if minor == 3:
            del self.handles[data]
            if self.fault == 'lost-close': raise TimeoutError('lost close')
            return 0,b''
        if minor in (4,5):
            h,count=data[:4],int.from_bytes(data[4:8],'little'); name,offset=self.handles[h]
            if minor == 5:
                assert count == len(data)-8 and count <= 1800
                self.files[name].extend(data[8:]); self.writes += 1
                return 0,struct.pack('<I',count-1 if self.fault == 'short-write' else count)
            part=bytes(self.files[name][offset:offset+count]); self.handles[h][1] += len(part)
            if self.fault == 'corrupt' and part: part=bytes([part[0]^1])+part[1:]
            return 0,struct.pack('<I',len(part))+part
        if minor == 7: del self.files[data[1:-1].decode()]; return 0,b''
        raise AssertionError('Outside file-only operations')

class UploadTests(unittest.TestCase):
    def test_packages_signature_and_sector_afterimages(self):
        for mode in package.SPECS:
            spec=package.bundle(mode)
            self.assertEqual(len(spec['payload']),266240)
            self.assertEqual(package.sha(spec['before']),spec['before_sha'])
            self.assertEqual(struct.unpack('<6I',spec['header'])[1],266240)
    def test_full_upload_is_verified_and_retained_without_stage(self):
        fs,report=Files(),{}; upload.upload(fs.rpc,upload.files(),report,lambda:None)
        self.assertEqual({n:bytes(d) for n,d in fs.files.items()},upload.files())
        self.assertTrue(all(x['verified'] and x['closed'] for x in report['files']))
        self.assertEqual(fs.handles,{})
        self.assertFalse(report['installer_staged'] or report['reset_requested'])
    def test_existing_file_is_preserved_before_any_write(self):
        fs=Files('exists')
        with self.assertRaises(RuntimeError): upload.upload(fs.rpc,upload.files(),{},lambda:None)
        self.assertEqual(fs.writes,0); self.assertNotIn((4826,7),fs.calls)
    def test_corrupt_or_short_write_never_stages_and_removes_new_files(self):
        for fault in ('short-write','corrupt'):
            fs,report=Files(fault),{}
            with self.subTest(fault=fault),self.assertRaises(RuntimeError): upload.upload(fs.rpc,upload.files(),report,lambda:None)
            self.assertTrue(report['failure_files_removed_verified']); self.assertEqual(fs.files,{})
            if fault == 'short-write': self.assertEqual(fs.writes,1)
    def test_lost_close_is_never_replayed(self):
        fs,report=Files('lost-close'),{}
        with self.assertRaises(TimeoutError): upload.upload(fs.rpc,upload.files(),report,lambda:None)
        self.assertEqual(fs.calls.count((4826,3)),1)
    def test_changed_file_rejected_before_rpc(self):
        fs,contents=Files(),upload.files(); contents[next(iter(contents))]=b'wrong'
        with self.assertRaises(RuntimeError): upload.upload(fs.rpc,contents,{},lambda:None)
        self.assertEqual(fs.calls,[])
    def test_two_short_write_only_rounds_require_later_complete_readback(self):
        fs=Files()
        for mode in package.SPECS:
            report={};upload.upload(fs.rpc,package.bundle(mode)['files'],report,lambda:None,verify_readback=False)
            self.assertEqual(len(report['files']),2)
            self.assertTrue(all(x['closed'] and x['written']==x['bytes'] and x['read']==0 and not x.get('verified') for x in report['files']))
        self.assertEqual({n:bytes(v) for n,v in fs.files.items()},upload.files())
    def test_full_four_file_framed_socket_fits_actual_wire_budgets(self):
        host_socket,peer=socket.socketpair(); fs,errors,report=Files(),[],{}
        channel=0x80280201
        class Recorder:
            def record(self,**event): pass
        def worker():
            stream=FrameStream()
            try:
                with peer:
                    peer.sendall(frame(0,b'\0'+struct.pack('<I',channel),0))
                    while True:
                        chunk=peer.recv(4096)
                        if not chunk:return
                        for packet in stream.feed(chunk):
                            p=packet[10:-2]
                            if packet[8]==0:
                                if p[:1]==b'\1':continue
                                assert p==b'\x08\1'; reply=frame(channel,b'\x09\1\1',0)
                            else:
                                major,minor,length=struct.unpack_from('<HHH',p,2)
                                result,body=((0,b'40.16_Main-App-P21NA_112.3\0') if major == 96 else fs.rpc(major,minor,p[8:])); assert len(p)==8+length
                                reply=frame(channel,b'\1'+p[1:2]+struct.pack('<HHBH',major,minor,result,len(body))+body)
                            peer.sendall(reply[:7]);peer.sendall(reply[7:])
            except Exception as error:errors.append(error)
        thread=threading.Thread(target=worker);thread.start()
        try:
            host_socket.settimeout(.5); wire=Wire(host_socket,Recorder(),time.monotonic()+60);wire.handshake()
            upload.upload(wire.rpc,upload.files(),report,wire.begin_cleanup)
            self.assertLess(wire.tx,768*1024);self.assertLess(wire.rx,768*1024)
            self.assertEqual(len(report['retained_files']),4)
        finally: host_socket.close();thread.join(10)
        self.assertFalse(thread.is_alive());self.assertEqual(errors,[])

class ActivationTests(unittest.IsolatedAsyncioTestCase):
    async def test_preflight_establishes_link_before_rpc(self):
        class Session:
            report={}
            async def read_status(self,queries):
                self.report={'connect_response':'accepted','queries':[{'text':'40.16_Main-App-P21NA_112.3'}]}
            async def rpc(self,major,minor,data=b''):
                assert 'connect_response' in self.report,'RPC before native link handshake'
                if major==96:return 0,b'40.16_Main-App-P21NA_112.3\0'
                if major==4106:return 0,b'\x60'
                return 0,b'\1' if minor==6 else b'\0'
        with patch.object(host,'keep_awake',return_value=None):await host.preflight(Session(),{})
    async def test_no_stage_before_observer_ready(self):
        class Session:
            spec={'mode':'diagnostic'}
            async def rpc(self,*args):raise AssertionError('Stage before ready')
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(FileNotFoundError):await host.stage_restart(Session(),Path(tmp),{},lambda:None)
    async def test_ambiguous_stage_never_restarts_or_permits(self):
        class Session:
            spec=package.bundle('diagnostic')
            async def rpc(self,*args):raise TimeoutError('Lost stage acknowledgement')
        with tempfile.TemporaryDirectory() as tmp:
            run=Path(tmp);(run/'observer-ready').write_text('READY_FOR_ONE_SIGNED_STAGE_AND_RESTART')
            with patch.object(host,'PRIVATE',run),patch.object(host,'send_restart_once',side_effect=AssertionError('restart')):
                with self.assertRaises(TimeoutError):await host.stage_restart(Session(),run,{},lambda:None)
            self.assertFalse((run/'permit-worker-execution').exists())
            self.assertTrue((run/'ram-flash-diagnostic-attempt.json').exists())
    async def test_interrupted_restart_is_permitted_only_after_ack_and_send_begun(self):
        class Session:
            spec=package.bundle('diagnostic')
            async def rpc(self,*args):return 0,b''
        async def restart(session,record,persist):
            record['restart_transmission_begun']=True;raise TimeoutError('partial send')
        with tempfile.TemporaryDirectory() as tmp:
            run=Path(tmp);(run/'observer-ready').write_text('READY_FOR_ONE_SIGNED_STAGE_AND_RESTART')
            with patch.object(host,'PRIVATE',run),patch.object(host,'send_restart_once',side_effect=restart):
                with self.assertRaises(TimeoutError):await host.stage_restart(Session(),run,{},lambda:None)
            self.assertTrue((run/'permit-worker-execution').exists())
    async def test_session_refuses_wrong_stage_and_all_other_writes_before_sending(self):
        class Client:
            async def write_gatt_char(self,*args,**kwargs):raise AssertionError('No transmission allowed')
        session=host.WorkerSession(Client(),package.bundle('diagnostic'))
        for op,data in (((4842,1),b'wrong'),((4842,2),b''),((4826,5),b'bytes'),((4562,0),b'')):
            with self.subTest(op=op),self.assertRaises(RuntimeError):await session.rpc(*op,data)
    async def test_one_pin_two_short_checks_with_separate_completion_guards(self):
        class Ready:
            polls=0
            def is_set(self):self.polls+=1;return self.polls>=4
        class Server:
            round_started=[threading.Event(),threading.Event()]
            round_finished=[Ready(),Ready()]
            finished=threading.Event()
            error=None
        class Connection(upload.WorkerConnection):
            def __init__(self):
                self.server=Server();self.calls=[]
                self.report={'queries':[{'text':'40.16_Main-App-P21NA_112.3'}]}
            async def request(self,major,minor,data=b'',secret=False):
                self.calls.append((major,minor))
                if (major,minor)==(4664,22):return struct.pack('<4I',10,10,10,10)
                if (major,minor)==(4664,0):return b'\1'
                if (major,minor)==(5296,6):return b'\1'
                return b'\0'
        s=Connection()
        with patch.object(upload.asyncio,'sleep',return_value=None):await s.check(1234)
        self.assertEqual(s.calls.count((4664,4)),1)
        self.assertEqual(s.calls.count((5296,8)),2);self.assertEqual(s.calls[-1],(4664,15))
    async def test_keep_awake_is_only_fixed_temporary_power_request(self):
        class Session:
            channel=1
            async def exchange(self,request,predicate):
                self.request=request
                response=frame(1,b'\1\xaf'+struct.pack('<HHBH',4674,2,0,0))
                assert predicate(response);return response
        s=Session();await host.keep_awake(s)
        self.assertEqual(s.request[12:18],struct.pack('<HHH',4674,2,0))

class AcceptanceTests(unittest.TestCase):
    def test_default_and_no_owner_readiness_never_access_usb(self):
        with patch.object(package,'validate_preparation',return_value={}),patch.object(probe:=host.probe,'probe_inventory',side_effect=AssertionError('USB')):
            self.assertEqual(host.main([]),0)
            with self.assertRaises(RuntimeError):host.main(['--execute'])
    def test_required_full_image_and_log_markers_cannot_be_substituted(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(RuntimeError):host.verify(Path(tmp),'',package.bundle('diagnostic'))
    def test_write_acknowledgements_without_independent_readback_are_refused(self):
        with tempfile.TemporaryDirectory(dir=package.PRIVATE) as tmp:
            run=Path(tmp);(run/'upload-result.json').write_text(json.dumps({'status':'BOTH_SIGNED_WORKERS_WIFI_UPLOAD_BLE_READBACK_PENDING'}))
            with self.assertRaises(RuntimeError):host.uploaded(run)

if __name__=='__main__':unittest.main(verbosity=2)
