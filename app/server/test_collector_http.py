"""Loopback native HTTP commissioning, durable delivery and service lifecycle."""
from hashlib import sha256
from http.client import HTTPConnection,HTTPException
import json
import os
from pathlib import Path
import socket
import struct
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import zlib
from . import collector_http as module
from .collector_http import CollectorHttpListener,commission,load_plan,HOOKS
from .collector_delivery import CollectorListener as Delivery
from .collector_protocol import MEDIA_TYPE,encode_file,decode_file,verify_ack
from .collector_store import CollectorStore
from .onboard_host import configure_native,read_profile,DATABASE
from .test_collector_delivery import MID,SERIAL,native_file

def protect(raw,decrypt=False):return raw

def wide_branch(at,target):
    delta=(target-at-4)&0x1ffffff;s=delta>>24&1;i1=delta>>23&1;i2=delta>>22&1
    a=0xF000|s<<10|(delta>>12&1023)
    b=0x9000|((1^(i1^s))<<13)|((1^(i2^s))<<11)|(delta>>1&2047)
    return struct.pack('<HH',a,b)

def synthetic_image(profile):
    image=bytearray(0x200000)
    record=struct.pack('<III16s32s',0x31444D52,1,profile.serial,profile.device,profile.secret)
    image[0x1F0400:0x1F0440]=record+struct.pack('<I',zlib.crc32(record))
    for off,cmd,pointer in ((0x24EB4,4,0x081F15ED),(0x24EC0,5,0x081F1701)):
        struct.pack_into('<HHI',image,off-4,4826,cmd,pointer)
    for i,(at,tramp,prefix) in enumerate(HOOKS):
        image[at-0x08000000:at-0x08000000+4]=wide_branch(at,0x081EC000+i*0x100)
        if tramp:
            image[tramp-0x08000000:tramp-0x08000000+8]=prefix+wide_branch(tramp+4,at+4)
    return bytes(image)  # Format fixture, never a flashable/qualified image.

def free_port():
    with socket.socket() as s:s.bind(('127.0.0.1',0));return s.getsockname()[1]

class HttpReceiverTests(unittest.TestCase):
    def setUp(self):
        root=Path(__file__).resolve().parents[1]/'private/test-workspaces';root.mkdir(parents=True,exist_ok=True)
        temp=tempfile.TemporaryDirectory(dir=root);self.addCleanup(temp.cleanup);self.root=Path(temp.name)/"onboard"
        configure_native(self.root,MID,SERIAL,'127.0.0.1',free_port(),protect)
        self.profile=read_profile(self.root,protect);self.port=free_port()
        while self.port==self.profile.port:self.port=free_port()
        self.image=synthetic_image(self.profile);self.digest=sha256(self.image).hexdigest()
    def setup_plan(self,peer='127.0.0.1'):
        return commission(self.root,self.image,self.digest,peer,self.port,protect=protect)
    def listener(self,peer='127.0.0.1'):
        self.setup_plan(peer);listener=CollectorHttpListener(self.root,protect=protect);self.addCleanup(listener.close)
        listener.start();self.assertTrue(listener.ready.wait(2));self.assertEqual(listener.status()['state'],'waiting');return listener
    def packet(self,number=10,cycles=range(12)):
        p=self.profile;return encode_file(p.device,SERIAL,number,native_file(cycles),p.secret)
    def send(self,packet):
        connection=HTTPConnection('127.0.0.1',self.port,timeout=3)
        try:
            connection.request('POST','/upload/native-v1',packet,{'Content-Type':MEDIA_TYPE})
            response=connection.getresponse();return response.status,response.read()
        finally:connection.close()
    def wait(self,predicate,seconds=3):
        deadline=time.monotonic()+seconds
        while time.monotonic()<deadline:
            if predicate():return
            threading.Event().wait(.01)
        self.fail('Receiver did not reach expected state')
    def test_no_plan_opens_no_listener_and_does_not_create_inbox(self):
        with patch.object(module,'server') as factory:
            listener=CollectorHttpListener(self.root,protect=protect);listener.start();listener.close()
        factory.assert_not_called();self.assertFalse((self.root/DATABASE).exists())
        self.assertEqual(listener.status()['state'],'unconfigured')
    def test_commission_is_separate_exclusive_and_does_not_listen(self):
        legacy=self.root/'native-delivery-image.bin';legacy.write_bytes(b'legacy-image-unchanged')
        with patch.object(module,'server') as factory:self.setup_plan()
        factory.assert_not_called();self.assertEqual(legacy.read_bytes(),b'legacy-image-unchanged')
        self.assertEqual(load_plan(self.root,protect=protect)[2]['image_sha256'],self.digest)
        with self.assertRaises(ValueError):self.setup_plan()
    def test_foreign_profile_missing_hooks_and_wrong_digest_are_rejected_before_commission(self):
        altered=bytearray(self.image);altered[0x1F040C]^=1
        for image,digest in ((bytes(altered),sha256(altered).hexdigest()),(bytes(0x200000),sha256(bytes(0x200000)).hexdigest()),(self.image,'0'*64)):
            with self.subTest(digest=digest):
                with self.assertRaises(ValueError):commission(self.root,image,digest,'127.0.0.1',self.port,protect=protect)
        self.assertFalse((self.root/module.PLAN).exists())
    def test_superseded_v1_hook_and_plan_never_activate_the_corrected_receiver(self):
        old=bytearray(self.image);old[0x1EA800:0x1EA804]=old[0x1EA948:0x1EA94C];old[0x1EA948:0x1EA94C]=bytes(4)
        with self.assertRaises(ValueError):commission(self.root,bytes(old),sha256(old).hexdigest(),'127.0.0.1',self.port,protect=protect)
        (self.root/'native-http-delivery.json').write_text('{}',encoding='utf-8')
        with patch.object(module,'server') as factory:
            listener=CollectorHttpListener(self.root,protect=protect);listener.start();listener.close()
        factory.assert_not_called();self.assertEqual(listener.status()['state'],'unconfigured')

    def test_changed_saved_image_blocks_start_before_binding(self):
        self.setup_plan();image=self.root/module.IMAGE;raw=bytearray(image.read_bytes());raw[-1]^=1;image.write_bytes(raw)
        with patch.object(module,'server') as factory:
            listener=CollectorHttpListener(self.root,protect=protect);listener.start();listener.close()
        factory.assert_not_called();self.assertEqual(listener.status()['state'],'blocked')
    def test_durable_upload_duplicate_retry_and_receiver_restart_share_app_history(self):
        listener=self.listener();raw=self.packet();status,ack=self.send(raw)
        self.assertEqual(status,200);self.assertTrue(verify_ack(ack,decode_file(raw,lambda _:self.profile.secret),self.profile.secret))
        self.wait(lambda:listener.status()['session_samples']==12 and listener.status()['active_uploads']==0)
        listener.close();reopened=CollectorHttpListener(self.root,protect=protect);self.addCleanup(reopened.close);reopened.start()
        status,ack2=self.send(raw);self.assertEqual(status,200);self.assertEqual(ack,ack2)
        self.wait(lambda:reopened.status()['completed_connections']==1)
        self.assertEqual(reopened.status()['session_samples'],0);self.assertEqual(reopened.status()['duplicate_files'],1)
        self.assertFalse(reopened.status()['image_attested'])
        self.assertFalse(reopened.status('another-mower')['configured'])
        self.assertEqual(CollectorStore(self.root/DATABASE).boot_window(MID,SERIAL)[0][0]['samples'],12)
    def test_wrong_peer_is_closed_before_protocol_or_store_work(self):
        listener=self.listener('127.0.0.2')
        with patch.object(CollectorStore,'accept',side_effect=AssertionError('Foreign peer reached inbox')) as accept:
            with self.assertRaises((HTTPException,OSError)):self.send(self.packet())
        self.wait(lambda:listener.status()['rejected_peer_connections']==1);accept.assert_not_called()
        self.assertEqual(listener.status()['session_samples'],0)
    def test_wrong_hmac_reports_failure_without_data_or_credentials(self):
        listener=self.listener();raw=self.packet();raw=raw[:-1]+bytes([raw[-1]^1])
        self.assertEqual(self.send(raw)[0],401)
        self.wait(lambda:listener.status()['rejected_uploads']==1)
        self.assertEqual(listener.status()['last_error'],'upload_authentication')
        self.assertNotIn(self.profile.secret.hex(),json.dumps(listener.status()))
        self.assertEqual(CollectorStore(self.root/DATABASE).saved_logs(MID,SERIAL)['files'],[])
    def test_broken_progress_observer_cannot_suppress_durable_ack(self):
        self.setup_plan();listener=CollectorHttpListener(self.root,protect=protect);self.addCleanup(listener.close)
        with patch.object(listener,'observe',side_effect=RuntimeError('Synthetic observer failure')):
            listener.start();status,ack=self.send(self.packet())
        self.assertEqual(status,200)
        self.assertTrue(verify_ack(ack,decode_file(self.packet(),lambda _:self.profile.secret),self.profile.secret))
        self.assertEqual(CollectorStore(self.root/DATABASE).boot_window(MID,SERIAL)[0][0]['samples'],12)
    def test_service_stop_interrupts_partial_body_without_committing(self):
        listener=self.listener();connection=socket.create_connection(('127.0.0.1',self.port),timeout=3)
        self.addCleanup(connection.close)
        connection.sendall(b'POST /upload/native-v1 HTTP/1.0\r\nContent-Type: '+MEDIA_TYPE.encode()+b'\r\nContent-Length: 1000\r\n\r\npartial')
        self.wait(lambda:listener.status()['active_uploads']==1);start=time.monotonic();listener.close()
        self.assertLess(time.monotonic()-start,3)
        self.assertEqual(CollectorStore(self.root/DATABASE).saved_logs(MID,SERIAL)['files'],[])
    @unittest.skipUnless(os.environ.get("RML_NATIVE_BUILD"),"Set exact private RML_NATIVE_BUILD for compiled integration")
    def test_compiled_native_owner_delivers_into_app_history_after_pc_outage_and_lost_ack(self):
        # Real compiled client/lifecycle and real loopback HTTP/SQLite. Radio,
        # native task scheduling, physical driver and source files remain mocks.
        import os
        import select
        import sys
        sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'firmware-research'))
        from test_http_native import NativeVM
        from fastapi.testclient import TestClient
        from .main import create_app
        from .service import CompanionService
        from .store import Store
        from .test_map_location_service import Client
        build=os.environ.get('RML_NATIVE_BUILD')
        self.assertTrue(build,'Set the exact qualified RML_NATIVE_BUILD')
        # Match the app cloud fixture identity, without a real account or radio.
        appmid='location-fixture'
        p=self.profile
        raw=(self.root/'receiver.dpapi').read_bytes()
        document=json.loads(raw);document['mower_id']=appmid
        (self.root/'receiver.dpapi').write_text(json.dumps(document),encoding='utf-8')
        self.profile=read_profile(self.root,protect)
        self.setup_plan()
        owner=self
        class Wire:
            response=bytearray()
            connection=None
            drop=True
            writes=0
            def open(w):
                try:w.connection=socket.create_connection(('127.0.0.1',owner.port),timeout=.1)
                except OSError:return -1
                return 1
            def write(w,data):
                w.connection.sendall(data);w.writes+=1;return len(data)
            def pump(w):
                if w.connection is None:return
                if select.select([w.connection],[],[],.02)[0]:
                    data=w.connection.recv(4096)
                    if data and not w.drop:w.response.extend(data)
                    if not data:w.drop=False
            def close(w):
                if w.connection is not None:w.connection.close();w.connection=None
        wire=Wire()
        vm=NativeVM(build,files={10:native_file(),11:native_file(range(12,24))},wire=wire,
                    device=p.device,key=p.secret,serial=p.serial);vm.auto=True
        for _ in range(60):vm.tick()  # Five simulated minutes with PC unavailable.
        self.assertEqual(wire.writes,0);self.assertEqual(vm.status()[10],0)
        listener=Delivery(self.root,protect=protect);listener.start();self.addCleanup(listener.close)
        self.assertTrue(listener.http.ready.wait(2))
        vm.until(lambda:vm.status()[10]==2 and vm.status()[2]==0,limit=180)
        self.assertEqual(vm.owners(),(0,0,0))
        self.assertEqual(listener.http.status()['session_samples'],24)
        self.assertEqual(listener.http.status()['duplicate_files'],1)
        listener.close()
        # Reopen the actual app service against the same durable inbox. Its
        # history endpoints must not make any Bluetooth/cloud read.
        inbox=self.root
        class FixtureClient(Client):
            def mower(self,mid):
                result=super().mower(mid)
                result['data']['attributes']['system']['serialNumber']=p.serial
                return result
        service=CompanionService(Store(inbox.parent/'observations.sqlite3'),FixtureClient,
            collector_listener=Delivery(inbox,protect=protect))
        self.addCleanup(service.close);service.connect('fixture','fixture')
        service.client.request=lambda *a,**kw:self.fail('History attempted cloud access')
        with TestClient(create_app(service)) as client:
            files=client.get('/api/native-telemetry/collector',params={'expected_mower_id':appmid})
            self.assertEqual(files.status_code,200,files.text)
            self.assertEqual(len(files.json()['files']),2)
            self.assertEqual(files.json()['delivery']['transport'],'native-http')
            history=client.get('/api/telemetry-history',params={'expected_mower_id':appmid,'expected_source':'cloud','view':'native_logs'})
            self.assertEqual(history.status_code,200,history.text)
            self.assertEqual(history.json()['delivery']['samples_in_window'],24)

    def test_app_delivery_facade_preserves_unconfigured_rpc_status(self):
        listener=Delivery(self.root,protect=protect);listener.start();self.addCleanup(listener.close)
        self.assertEqual(listener.status(),listener.rpc.status())
        self.assertEqual(listener.status()['state'],'unconfigured')

if __name__=='__main__':unittest.main(verbosity=2)
