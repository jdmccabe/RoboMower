"""Delivery state/cleanup tests with simulated sessions. No owner hardware access."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import struct
import threading
import unittest
from unittest.mock import AsyncMock,Mock,patch
from uuid import uuid4

import app_wifi_delivery_worker as worker
from app.server.firmware_jobs import DELIVERY_PHASES,validate_result
from app.server.firmware_preflight import contract,SCHEMA_SHA256


def job(mode='restore'):
    schema=contract();digest=schema['images']['baseline']['sha256']
    return {'id':str(uuid4()),'mower_id':'fixture','serial_number':123456789,'mode':mode,'operation':'wifi_delivery',
        'contract_sha256':SCHEMA_SHA256,'expected_before_sha256':digest,'expected_after_sha256':digest,
        'network':{'bind':'192.168.1.10','client_ip':'192.168.1.20','port':18443}}


class BaseSession:
    def __init__(self,driver,files):
        self.driver=driver;self.files=files;self.level=0;self.endpoint=worker.ORIGINAL;self.calls=[];self.handles={};self.offsets={}
        self.channel=9;self.report={};self.target=b'';self.fail_restore=False
    def prepare_request(self,packet):return packet
    async def authenticate_service(self,key):self.level=2
    async def service(self,major,minor,data=b''):
        self.calls.append((major,minor,data))
        if (major,minor)==(4664,0):return bytes([self.level])
        if (major,minor)==(4664,15):self.level=0;return b''
        if (major,minor)==(5296,5):return self.endpoint
        if (major,minor)==(5296,4):
            self.endpoint=data
            if data==worker.ORIGINAL and self.fail_restore:raise TimeoutError('Simulated lost restore ACK')
            return b''
        raise AssertionError((major,minor))
    async def rpc(self,major,minor,data=b''):
        self.calls.append((major,minor,data))
        assert major==4826 and minor in (2,3,4),'Non-read file request'
        if minor==2:
            name=data[5:-1].decode();assert data[:5]==b'\0\1\0\0\0' and name in self.files
            handle=struct.pack('<I',len(self.handles)+1);self.handles[handle]=name;self.offsets[handle]=0;return 0,handle
        if minor==3:del self.handles[data];return 0,b''
        handle=data[:4];count=int.from_bytes(data[4:],'little');content=self.files[self.handles[handle]]
        chunk=content[self.offsets[handle]:self.offsets[handle]+count];self.offsets[handle]+=len(chunk)
        return 0,struct.pack('<I',len(chunk))+chunk


class DeliveryWorkerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp=TemporaryDirectory(dir=worker.PRIVATE/'test-workspaces');self.addCleanup(temp.cleanup);self.root=Path(temp.name)
        for target,value in (('PRIVATE',self.root),('configuration',Mock(return_value=worker.host.accepted.ADDRESS))):
            item=patch.object(worker,target,value);item.start();self.addCleanup(item.stop)
        self.preparation=patch.object(worker.host,'preparation');self.preparation.start();self.addCleanup(self.preparation.stop)
        self.local=patch.object(worker.checks,'local_packages');self.local.start();self.addCleanup(self.local.stop)

    def driver(self,files_present=True,pin=None):
        driver=worker.WifiDeliveryDriver(job(),pin);self.addCleanup(lambda:None)
        session_type=worker.delivery_session(BaseSession,driver.record,driver.persist)
        driver.session=session_type(driver,dict(driver.spec['files']) if files_present else {})
        driver.client=SimpleNamespace(__aexit__=AsyncMock())
        async def connect():
            driver.record.update(identity_verified=True,identity={'serial_number':123456789,'version':worker.checks.VERSION})
        driver.connect=connect
        driver.kernel.no_debugger=Mock();driver.kernel.startup.pico_absent=Mock()
        driver.kernel.startup.close=AsyncMock()
        driver.kernel.startup.listing=AsyncMock(return_value=[{'path':name} for name in driver.session.files])
        async def fingerprints(session,image,record,field,persist):
            assert image==driver.before
            record[field]=deepcopy(contract()['images']['baseline']['blocks']);persist()
        driver.kernel.fingerprint_image=fingerprints
        async def getter(session,major,minor):
            if (major,minor)==(4664,0):return bytes([session.level])
            method=next(row for row in driver.declared['methods'] if row['operation']==[major,minor])
            value=method['gate'].get('equals',84)
            return int(value).to_bytes(method['outputs'][0][2],'little')
        item=patch.object(worker.host.access,'getter',new=getter);item.start();self.addCleanup(item.stop)
        return driver

    async def test_complete_cached_flow_has_no_pin_listener_firewall_redirect_or_install(self):
        driver=self.driver();session=driver.session
        with patch.object(worker.subprocess,'Popen',side_effect=AssertionError('Must not launch firewall')):
            for phase in DELIVERY_PHASES:await getattr(driver,phase)()
            await driver.close()
        result=driver.result();validate_result(driver.job,result)
        self.assertEqual(result['delivery'],'already_cached');self.assertEqual(result['operator_pin_requests_sent'],0)
        self.assertFalse(any(op[:2]==(5296,4) for op in session.calls))
        self.assertEqual(result['file_readbacks'],[{'name':name,'bytes':len(data),'sha256':worker.sha256(data).hexdigest()}
            for name,data in driver.spec['files'].items()])
        self.assertNotIn('pin',result);self.assertIsNone(driver.pin)

    async def test_missing_files_and_no_pin_stop_before_endpoint_or_listener(self):
        driver=self.driver(False)
        with self.assertRaisesRegex(RuntimeError,'Enter or save'):await driver.preflight()
        session=driver.session;await driver.close()
        self.assertFalse(any(op[:2]==(5296,4) for op in session.calls));self.assertFalse(driver.firewall_run.exists())

    async def test_uploaded_pair_restores_endpoint_and_requires_independent_full_readback(self):
        driver=self.driver(False,'0427');session=driver.session
        await driver.preflight()
        driver.server=SimpleNamespace(stop=threading.Event(),finished=threading.Event(),error=None,report={})
        async def operator(instance,major,minor,data=b'',secret=False):
            if (major,minor)==(4664,22):return struct.pack('<4I',1,1,1,1)
            if (major,minor)==(4664,4):self.assertTrue(secret);instance.level=1;return b''
            if (major,minor)==(4664,0):return bytes([instance.level])
            if (major,minor)==(5296,8):
                instance.files.update(driver.spec['files']);driver.server.finished.set()
                driver.server.report.update(status='SIGNED_FILES_UPLOADED_INDEPENDENT_BLE_READBACK_PENDING',
                    expected_mower_identity_matched=True,lan_signature_sent_once=True,lan_login_level_verified=2,lan_login_after_logout=0,
                    retained_files=list(driver.spec['files']),files=[{'name':name,'bytes':len(content),'sha256':worker.sha256(content).hexdigest(),
                        'written':len(content),'closed':True} for name,content in driver.spec['files'].items()])
                return b''
            raise AssertionError((major,minor))
        with patch.object(worker.TrustSession,'request',new=operator):
            for phase in DELIVERY_PHASES[2:]:await getattr(driver,phase)()
        await driver.close();result=driver.result();validate_result(driver.job,result)
        self.assertEqual(result['delivery'],'wifi_uploaded');self.assertEqual(result['operator_pin_requests_sent'],1)
        def leaves(item):
            if isinstance(item,dict):return [leaf for value in item.values() for leaf in leaves(value)]
            if isinstance(item,list):return [leaf for value in item for leaf in leaves(value)]
            return [item]
        self.assertEqual(session.endpoint,worker.ORIGINAL);self.assertNotIn('0427',leaves(result));self.assertIsNone(driver.pin)
        writes=[op for op in session.calls if op[:2]==(5296,4)];self.assertEqual(len(writes),2)
        self.assertFalse(any(op[0] in (4842,4562) for op in session.calls))

    async def test_lost_restore_ack_is_never_replayed_by_failure_cleanup(self):
        driver=self.driver(False,'0427');await driver.preflight();await driver.redirect();session=driver.session
        session.fail_restore=True
        with self.assertRaises(TimeoutError):await driver.restore_endpoint()
        await driver.close()
        self.assertEqual(sum(op[:2]==(5296,4) and op[2]==worker.ORIGINAL for op in session.calls),1)
        self.assertNotIn('endpoint_restored',driver.record)
        with self.assertRaises(RuntimeError):await driver.restore_endpoint()

    async def test_failed_terminal_transfer_evidence_survives_error_logout_and_cleanup(self):
        driver=self.driver(False,'0427');await driver.preflight();await driver.redirect()
        receipt={'error':'RuntimeError','transfer_diagnostics':{'storage':{'free_blocks':5},
                 'last_write':{'offset':160200,'requested_bytes':1800,'native_result':1,'returned_length':0}}}
        driver.server=SimpleNamespace(stop=threading.Event(),finished=threading.Event(),error='RuntimeError',report=receipt)
        async def operator(instance,major,minor,data=b'',secret=False):
            if (major,minor)==(4664,22):return struct.pack('<4I',1,1,1,1)
            if (major,minor)==(4664,4):instance.level=1;return b''
            if (major,minor)==(4664,0):return bytes([instance.level])
            if (major,minor)==(5296,8):driver.server.finished.set();return b''
            raise AssertionError((major,minor))
        with patch.object(worker.TrustSession,'request',new=operator):
            with self.assertRaisesRegex(RuntimeError,'did not finish'):await driver.transfer()
        self.assertEqual(driver.record['lan'],receipt)
        self.assertTrue(driver.record['lan_terminal']);self.assertEqual(driver.record['lan_error'],'RuntimeError')
        self.assertEqual(driver.session.level,0)
        await driver.close()
        saved=json.loads((driver.run/'result.json').read_text())
        self.assertEqual(saved['lan'],receipt);self.assertTrue(saved['endpoint_restored'])
        self.assertNotIn(json.dumps('0427'),json.dumps(saved));self.assertIsNone(driver.pin)

    async def test_report_snapshot_waits_for_terminal_server_and_does_not_share_mutable_rows(self):
        driver=self.driver()
        driver.server=SimpleNamespace(stop=threading.Event(),finished=threading.Event(),error=None,
            report={'transfer_diagnostics':{'last_write':{'offset':1800}}})
        driver.capture_terminal_transfer()
        self.assertNotIn('lan',driver.record)
        self.assertIsNone(driver.failure_report())
        driver.server.finished.set();driver.capture_terminal_transfer()
        driver.server.report['transfer_diagnostics']['last_write']['offset']=3600
        self.assertEqual(driver.record['lan']['transfer_diagnostics']['last_write']['offset'],1800)
        self.assertEqual(driver.failure_report(),driver.record['lan'])

    async def test_authentication_and_trigger_are_one_shot_and_stage_reset_frames_are_refused(self):
        driver=self.driver(False,'0427');session=driver.session
        driver.record.update(endpoint_redirected=True)
        with patch.object(worker.TrustSession,'request',new=AsyncMock(return_value=b'')) as send:
            await session.request(4664,4,b'\xab\x01',secret=True)
            with self.assertRaises(RuntimeError):await session.request(4664,4,b'\xab\x01',secret=True)
            driver.record['operator_verified']=True
            await session.request(5296,8)
            with self.assertRaises(RuntimeError):await session.request(5296,8)
            self.assertEqual(send.await_count,2)
        from ble_status import frame
        for op in ((4842,1),(4842,2),(4562,0),(4826,5),(4826,7)):
            with self.assertRaises(RuntimeError):session.prepare_request(frame(9,b'\0\xaf'+struct.pack('<HHH',*op,0)))
        packet=frame(9,b'\0\xaf'+struct.pack('<HHH',5296,8,0))
        session.prepare_request(packet)
        with self.assertRaises(RuntimeError):session.prepare_request(packet)

    async def test_partial_or_wrong_existing_files_are_preserved(self):
        for partial in (True,False):
            driver=self.driver();session=driver.session
            name=next(iter(session.files))
            if partial:del session.files[name];driver.kernel.startup.listing.return_value=[{'path':n} for n in session.files]
            else:session.files[name]=b'wrong cached content'
            before=dict(session.files)
            with self.assertRaises(RuntimeError):await driver.preflight()
            await driver.close();self.assertEqual(session.files,before)

    async def test_firewall_handoff_is_hidden_scoped_and_cleaned_without_real_elevation(self):
        driver=self.driver(False,'0427');await driver.preflight()
        driver.firewall_run=self.root/'fake-firewall';commands=[]
        class Server:
            def __init__(self,*args):
                self.ready=threading.Event();self.finished=threading.Event();self.stop=threading.Event();self.error=None;self.report={}
            def serve(self):self.ready.set();self.finished.set()
        def spawn(command,**kwargs):
            commands.append(command)
            (driver.firewall_run/'firewall-state.json').write_text(json.dumps({'phase':'ready'}))
            return Mock(poll=Mock(return_value=None))
        with patch.object(worker.subprocess,'Popen',side_effect=spawn),patch.object(worker,'PackageServer',Server):
            await driver.listener()
        self.assertEqual(json.loads((driver.firewall_run/'test-config.json').read_text()),{'mode':'private-lan',**driver.network})
        self.assertIn('-Verb RunAs -WindowStyle Hidden',commands[0][-1]);self.assertNotIn('0427',str(commands))
        self.assertIn('allow_wifi_transport.ps1',commands[0][-1])
        (driver.firewall_run/'firewall-state.json').write_text(json.dumps({'phase':'removed'}))
        await driver.close()
        self.assertTrue((driver.firewall_run/'stop-firewall').exists());self.assertTrue(driver.record['firewall_removed'])
        self.assertTrue(driver.record['listener_stopped'])
        for name in ('stage','restart','startup','retire'):self.assertFalse(hasattr(driver,name))
