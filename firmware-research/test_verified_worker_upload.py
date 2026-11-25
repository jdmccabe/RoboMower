"""Offline transfer admission, exact byte transport, PIN and failure checks."""
import asyncio
import hashlib
import http.client
import socket
import struct
import tempfile
import threading
import time
import unittest
from pathlib import Path
from urllib.parse import urlencode
from unittest.mock import patch,AsyncMock
import test_owner_inert_upload as fixture
import verified_worker_upload as host
from ble_status import frame
from wifi_link_probe import FrameStream

class WireTests(unittest.TestCase):
    def test_allowed_hash_uses_exact_native_framing_and_response(self):
        left,right=socket.socketpair()
        try:
            wire=host.VerifiedWire(left,None,time.monotonic()+2,'fingerprints');wire.channel=55
            params=host.checksum_parameters(0x4000);digest=hashlib.sha256(b'block').digest()
            right.sendall(frame(55,b'\1\2'+struct.pack('<HHBH',5826,1,0,36)+struct.pack('<I',32)+digest))
            self.assertEqual(wire.rpc(5826,1,params),(0,struct.pack('<I',32)+digest))
            sent=FrameStream().feed(right.recv(4096))
            self.assertEqual(len(sent),1)
            self.assertEqual(sent[0][10:-2],b'\0\2'+struct.pack('<HHH',5826,1,len(params))+params)
        finally:left.close();right.close()

    def test_unsafe_commands_and_malformed_hashes_send_nothing(self):
        for mode in host.ROUNDS:
            left,right=socket.socketpair();right.settimeout(.005)
            try:
                wire=host.VerifiedWire(left,None,time.monotonic()+1,mode);wire.channel=55
                operations=[(4842,1,b''),(4562,0,b''),(4664,4,b'00'),(5296,4,b''),
                            (5826,1,b'\1\1\0ordinary-file\0'),(4698,10,b'nonempty')]
                if mode=='fingerprints':operations.extend([(4826,2,b''),(4826,5,b''),(4826,7,b'')])
                else:operations.append((5826,1,host.checksum_parameters(0)))
                for major,minor,data in operations:
                    with self.subTest(mode=mode,major=major,minor=minor),self.assertRaises(RuntimeError):wire.rpc(major,minor,data)
                with self.assertRaises(TimeoutError):right.recv(1)
                self.assertEqual(wire.tx,0)
            finally:left.close();right.close()

    def test_full_firmware_coverage_and_mismatch_stop(self):
        image=host.package.BASELINE.read_bytes();calls=[];report={}
        def rpc(major,minor,data):
            self.assertEqual((major,minor),(5826,1));offset=int(data[-7:-1],16);calls.append(offset)
            return 0,struct.pack('<I',32)+hashlib.sha256(image[offset:offset+0x4000]).digest()
        host.wifi_fingerprints(rpc,report)
        self.assertEqual(calls,list(range(0,0x200000,0x4000)));self.assertEqual(len(report['blocks']),128)
        self.assertEqual(report['status'],'ALL_128_FIRMWARE_BLOCKS_VERIFIED_OVER_WIFI')
        calls.clear()
        def bad(*args):calls.append(args);return 0,struct.pack('<I',32)+bytes(32)
        with self.assertRaises(RuntimeError):host.wifi_fingerprints(bad,{})
        self.assertEqual(len(calls),1)
        for offset in (-1,1,0x200000,True):
            with self.assertRaises(RuntimeError):host.checksum_parameters(offset)

    def test_serial_mismatch_prevents_hashes_and_files(self):
        class Fake:
            calls=[]
            def handshake(self):pass
            def rpc(self,*args):self.calls.append(args);return 0,struct.pack('<I',1)
        for mode in host.ROUNDS:
            wire=Fake();wire.calls=[]
            with self.assertRaises(RuntimeError):host.transfer_round(wire,mode,{},None)
            self.assertEqual(wire.calls,[(4698,10,b'')])

class FileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.template=host.transfer_template();host.package.validate_preparation()

    def model(self,mode,fault=None):
        contents=host.signed_bundle(mode)['files'];names=list(contents)
        return contents,names,fixture.Files(fault)

    def test_separate_provider_contains_both_signatures_and_preserves_old_module(self):
        import ram_worker_upload as original
        self.assertNotEqual(original.PRIVATE,self.template.PRIVATE)
        self.assertEqual(self.template.package.bundle,host.signed_bundle)
        files=self.template.files();self.assertEqual(len(files),4)
        self.assertEqual(sum(n.endswith('.sig') for n in files),2)
        self.assertTrue(all(len(v)==256 for n,v in files.items() if n.endswith('.sig')))

    def test_both_upload_rounds_write_exact_bytes_no_read_or_installer(self):
        for mode in host.package.SPECS:
            contents,names,fs=self.model(mode);report={}
            with patch.object(fixture,'PAYLOAD_NAME',names[0]),patch.object(fixture,'SIGNATURE_NAME',names[1]):
                self.template.upload(fs.rpc,contents,report,lambda:None,verify_readback=False)
            self.assertEqual({n:bytes(v) for n,v in fs.files.items()},contents)
            self.assertEqual(fs.handles,{})
            self.assertTrue(all(x['closed'] and x['written']==x['bytes'] for x in report['files']))
            self.assertNotIn((4826,4),fs.calls)
            self.assertFalse(report['installer_staged'] or report['reset_requested'])

    def test_existing_file_is_preserved_and_short_write_is_not_replayed(self):
        for fault in ('exists','short-write'):
            contents,names,fs=self.model('diagnostic');report={}
            if fault=='exists':fs.files[names[0]]=bytearray(b'preserve')
            else:fs.fault=fault
            with patch.object(fixture,'PAYLOAD_NAME',names[0]),patch.object(fixture,'SIGNATURE_NAME',names[1]):
                with self.assertRaises(RuntimeError):self.template.upload(fs.rpc,contents,report,lambda:None,verify_readback=False)
            if fault=='exists':
                self.assertEqual(fs.writes,0);self.assertEqual(fs.files[names[0]],b'preserve');self.assertNotIn((4826,7),fs.calls)
            else:
                self.assertEqual(fs.writes,1);self.assertEqual(fs.files,{})
                self.assertTrue(report['failure_files_removed_verified'])

    def test_empty_transfer_seal_is_rejected(self):
        with self.assertRaises(RuntimeError):host.validate_plan(dict(status='THREE_SESSION_TRANSFER_OFFLINE_QUALIFIED_NOT_EXECUTED',
            baseline_sha256=host.package.BASE_SHA,rounds=list(host.ROUNDS),sources={},proofs={}))

    def test_readback_accepts_idle_connected_but_write_gate_stays_closed(self):
        queries=[dict(name='node_version',result=0,text=host.startup.VERSION),dict(name='serial',result=0,value=123456789),
                 dict(name='battery',result=0,value=71),dict(name='fota_state',result=0,value=1),
                 dict(name='connection',result=0,value=2),dict(name='auto_apply',result=0,value=0),
                 dict(name='apply_later',result=0,value=0)]
        host.admit_readback(queries)
        with self.assertRaises(RuntimeError):host.startup.admit(queries)
        for index,value in ((2,19),(3,2),(4,1),(5,1),(6,1)):
            changed=[dict(x) for x in queries];changed[index]['value']=value
            with self.assertRaises(RuntimeError):host.admit_readback(changed)

class AuthTests(unittest.IsolatedAsyncioTestCase):
    async def test_delayed_native_reconnect_needs_no_duplicate_check(self):
        session=host.Connection(None);calls=[];sleeps=0
        session.server=type('Server',(),dict(round_started=[threading.Event() for _ in host.ROUNDS],
            round_finished=[threading.Event() for _ in host.ROUNDS],finished=threading.Event(),error=None))()
        session.server.round_started[0].set();session.server.round_finished[0].set()
        async def request(major,minor,data=b'',secret=False):
            calls.append((major,minor,secret))
            return {(4664,22):struct.pack('<4I',1,1,1,1),(4664,4):b'',(4664,0):b'\1',
                (5296,6):b'\1',(5296,7):b'\1',(4664,15):b''}[(major,minor)]
        async def sleep(_seconds):
            nonlocal sleeps
            sleeps+=1
            if sleeps==25:
                for event in session.server.round_started+session.server.round_finished:event.set()
        session.request=request
        with patch.object(host.asyncio,'sleep',new=sleep):await session.check(1234)
        self.assertEqual(calls.count((4664,4,True)),1);self.assertNotIn((5296,8,False),calls)
        self.assertEqual(calls[-1],(4664,15,False))

    async def test_three_rounds_use_one_pin_and_no_install_or_restart(self):
        import threading
        session=host.Connection(None);calls=[]
        session.server=type('Server',(),dict(round_started=[threading.Event() for _ in host.ROUNDS],
            round_finished=[threading.Event() for _ in host.ROUNDS],finished=threading.Event(),error=None))()
        for event in session.server.round_finished:event.set()
        async def request(major,minor,data=b'',secret=False):
            calls.append((major,minor,secret))
            return {(4664,22):struct.pack('<4I',1,1,1,1),(4664,4):b'',(4664,0):b'\1',
                (5296,6):b'\1',(5296,7):b'\0',(5296,8):b'',(4664,15):b''}[(major,minor)]
        session.request=request;await session.check(1234)
        self.assertEqual(calls.count((4664,4,True)),1);self.assertEqual(calls.count((5296,8,False)),3)
        self.assertEqual(calls[-1],(4664,15,False))
        self.assertTrue(all(major in (4664,5296) for major,_,_ in calls))

    async def test_failed_pin_is_not_retried_and_logs_out(self):
        session=host.Connection(None);calls=[]
        async def request(major,minor,data=b'',secret=False):
            calls.append((major,minor))
            if minor==22:return struct.pack('<4I',1,1,1,1)
            if minor==4:raise RuntimeError('rejected')
            return b''
        session.request=request
        with self.assertRaises(RuntimeError):await session.check(1234)
        self.assertEqual(calls,[(4664,22),(4664,4),(4664,15)])

class FormTests(unittest.TestCase):
    def test_loopback_form_is_masked_csrf_guarded_and_one_use(self):
        import verified_worker_pin_form as wrapper
        form=wrapper.form;submitted=[];done=threading.Event()
        def execute(pin):submitted.append(pin);done.set()
        with tempfile.TemporaryDirectory(dir=host.PRIVATE) as directory:
            state=Path(directory)/'state.json'
            with patch.object(form,'STATE_FILE',state),patch.object(form,'STATE',{'phase':'awaiting_local_input'}),patch.object(form,'execute',execute):
                server=wrapper.ThreadingHTTPServer(('127.0.0.1',0),wrapper.Handler)
                worker=threading.Thread(target=server.serve_forever);worker.start()
                try:
                    connection=http.client.HTTPConnection('127.0.0.1',server.server_port,timeout=2)
                    connection.request('GET','/'+form.TOKEN);reply=connection.getresponse();body=reply.read().decode()
                    self.assertEqual(reply.status,200);self.assertIn('type="password"',body)
                    self.assertIn('Verify Wi-Fi and upload packages',body)
                    for csrf,expected in (('invalid',403),(form.FORM_TOKEN,202),(form.FORM_TOKEN,409)):
                        connection.request('POST','/'+form.TOKEN,urlencode(dict(csrf=csrf,pin='1234')),
                            {'Content-Type':'application/x-www-form-urlencoded'})
                        reply=connection.getresponse();reply.read();self.assertEqual(reply.status,expected)
                    self.assertTrue(done.wait(1));self.assertEqual(submitted,['1234'])
                    self.assertNotIn('1234',state.read_text());connection.close()
                finally:server.shutdown();worker.join(2);server.server_close()

class ReadbackTests(unittest.IsolatedAsyncioTestCase):
    async def run_case(self,primary):
        import ram_flash_host
        import owner_inert_stage
        client=AsyncMock();client.__aenter__.return_value=client
        session=type('Session',(),{})();session.report={'handshake_response':'present','queries':[{}, {}, {'value':71}]}
        session.receive=lambda *_args:None
        session.read_status=AsyncMock()
        session.service=AsyncMock(side_effect=RuntimeError('cleanup logout failure'))
        session.authenticate_service=AsyncMock(side_effect=TimeoutError('primary status failure') if primary else None)
        with tempfile.TemporaryDirectory(dir=host.PRIVATE) as directory:
            run=Path(directory);(run/'upload-result.json').write_text('{"status":"pending"}')
            with patch.object(host,'signed_bundle',return_value={'files':{}}),\
                 patch.object(host.BleakScanner,'find_device_by_address',new=AsyncMock(return_value=object())),\
                 patch.object(host,'BleakClient',return_value=client),\
                 patch.object(ram_flash_host,'WorkerSession',return_value=session),\
                 patch.object(owner_inert_stage,'verify_files',new=AsyncMock()),\
                 patch.object(host.startup,'keep_awake',new=AsyncMock()),\
                 patch.object(host,'admit_readback',create=True),patch.object(host.startup,'close',new=AsyncMock()),\
                 patch.object(host,'service_key'),patch.object(host.asyncio,'sleep',new=AsyncMock()):
                with self.assertRaises(TimeoutError if primary else RuntimeError) as raised:await host.independent_readback(run)
            result=__import__('json').loads((run/'upload-result.json').read_text())
            self.assertIn('cleanup logout failure',result['readback_logout_error'])
            if primary:
                self.assertIn('primary status failure',str(raised.exception))
                self.assertIn('primary status failure',result['readback_primary_error'])
            self.assertNotIn('readback_final_login_level',result)

    async def test_primary_error_survives_failed_logout(self):await self.run_case(True)
    async def test_failed_logout_is_not_accepted_as_success(self):await self.run_case(False)

if __name__=='__main__':unittest.main(verbosity=2)
