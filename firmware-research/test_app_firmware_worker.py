"""Offline typed gates and actual sealed stage/restart calls; no BLE device opened."""
from copy import deepcopy
import io
from pathlib import Path
import gzip
import tempfile
import unittest
from unittest.mock import AsyncMock,Mock,patch
from uuid import uuid4

import app_firmware_worker as worker
from app.server.firmware_preflight import SCHEMA_SHA256,contract
from app.server.firmware_jobs import PHASES,validate_result
import test_verified_wireless_worker as fixtures


def job(mode='diagnostic'):
    spec=contract()['packages'][mode]
    return {'id':str(uuid4()),'mode':mode,'serial_number':123456789,'contract_sha256':SCHEMA_SHA256,
            'expected_before_sha256':spec['before_sha256'],'expected_after_sha256':spec['after_sha256']}


class AdapterTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.declared=contract();cls.spec=worker.host.package.bundle('diagnostic',signed=True)

    def setUp(self):
        temp=tempfile.TemporaryDirectory(dir=worker.PRIVATE/'test-workspaces');self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        p=patch.object(worker,'PRIVATE',self.root);p.start();self.addCleanup(p.stop)
        p=patch.object(worker,'configuration',return_value=worker.host.accepted.ADDRESS);p.start();self.addCleanup(p.stop)
        p=patch.object(worker,'verified_spec',return_value=(self.declared,self.spec));p.start();self.addCleanup(p.stop)
        self.driver=worker.FixedFirmwareDriver(job())

    def ready(self):
        self.driver.record.update(fixtures.prepared(self.spec),probe_mode='detached',recovery_pico_present=False,
            usb_pico_absent=True,pico_signal_leads_detached=True,owner_safe_space_confirmed=True,
            no_keypad_state_checks=[{'login_level':2}])
        self.driver.session=type('Session',(),{'spec':self.spec,'rpc':AsyncMock(return_value=(0,b'')),
            'service':AsyncMock(return_value=b'\2'),'channel':7,'prepare_request':lambda self,value:value})()
        self.driver.client=type('Client',(),{'write_gatt_char':AsyncMock(),'__aexit__':AsyncMock()})()
        self.driver.session.client=self.driver.client

    async def stage(self):
        with patch.object(self.driver.kernel,'fresh_status',new=AsyncMock()),patch.object(self.driver,'state',new=AsyncMock()):
            await self.driver.stage()

    async def test_typed_state_rejects_bad_width_boolean_motion_and_24_percent(self):
        self.driver.session=object()
        defaults={tuple(row['operation']):bytes([int(row['gate'].get('equals',25))])+bytes(row['outputs'][0][2]-1)
                  for row in self.declared['methods']}
        async def read(session,major,minor):return values[(major,minor)]
        values=deepcopy(defaults)
        with patch.object(worker.host.access,'getter',new=read):
            await self.driver.state(0)
            self.assertEqual(self.driver.record['battery_percent'],25)
            for operation,bad in (((4106,20),b'\x18'),((4586,2),b'\x03'),((4664,8),b'\x02'),
                                  ((4736,1),b'\x01'),((4586,6),b'\0'),((4664,0),b'\x02')):
                values={**defaults,operation:bad}
                with self.assertRaises(RuntimeError,msg=str(operation)):await self.driver.state(0)
            values={**defaults,(4664,0):b'\x02'};await self.driver.state(2)

    async def test_exact_stage_defers_restart_to_its_separate_phase_and_never_replays(self):
        self.ready();await self.stage()
        self.driver.session.rpc.assert_awaited_once_with(4842,1,self.spec['name'].encode().ljust(196,b'\0'))
        self.assertTrue(self.driver.record['stage_acknowledged']);self.assertFalse(self.driver.record['restart_transmission_begun'])
        self.driver.client.write_gatt_char.assert_not_awaited()
        self.assertEqual(self.driver.kernel.claim('diagnostic'),self.driver.run/'activation-attempt.json')
        with self.assertRaises(RuntimeError):await self.stage()
        self.assertEqual(self.driver.session.rpc.await_count,1)
        client=self.driver.client
        with patch.object(self.driver.kernel.startup,'close',new=AsyncMock()):await self.driver.restart()
        self.assertTrue(self.driver.record['restart_frame_transmitted']);self.assertGreater(client.write_gatt_char.await_count,0)

    async def test_lost_stage_ack_leaves_fresh_claim_and_sends_no_restart(self):
        self.ready();self.driver.session.rpc.side_effect=TimeoutError('lost stage ACK')
        with self.assertRaises(TimeoutError):await self.stage()
        self.assertTrue((self.driver.run/'activation-attempt.json').is_file())
        self.assertTrue(self.driver.record['stage_may_have_been_sent'])
        self.driver.client.write_gatt_char.assert_not_awaited()

    async def test_partial_restart_transmission_is_not_replayed(self):
        self.ready();await self.stage()
        self.driver.client.write_gatt_char.side_effect=TimeoutError('restart frame interrupted')
        with self.assertRaises(TimeoutError):await self.driver.restart()
        self.assertTrue(self.driver.record['restart_transmission_begun'])
        count=self.driver.client.write_gatt_char.await_count
        with self.assertRaises(RuntimeError):await self.driver.restart()
        self.assertEqual(self.driver.client.write_gatt_char.await_count,count)

    async def test_new_link_after_restart_cleans_service_session_but_never_retries_logout(self):
        self.ready();self.driver.record['restart_transmission_begun']=True;self.driver.authenticated=True
        self.driver.session.service=AsyncMock(return_value=b'\0');session=self.driver.session
        with patch.object(self.driver.kernel.startup,'close',new=AsyncMock()):await self.driver.close()
        self.assertEqual(session.service.await_args_list[0].args,(4664,15))
        self.ready();self.driver.authenticated=True;self.driver.logout_attempted=False
        self.driver.session.service.side_effect=TimeoutError('logout ACK lost');session=self.driver.session
        with self.assertRaises(TimeoutError):await self.driver.logout()
        with patch.object(self.driver.kernel.startup,'close',new=AsyncMock()):await self.driver.close()
        session.service.assert_awaited_once_with(4664,15)

    async def test_target_verification_is_required_before_retirement(self):
        self.driver.authenticate=AsyncMock()
        with self.assertRaises(RuntimeError):await self.driver.retire()
        self.driver.authenticate.assert_not_awaited()

    async def test_wrong_serial_is_rejected_before_service_authentication(self):
        client=type('Client',(),{'__aenter__':AsyncMock(),'__aexit__':AsyncMock()})()
        with patch.object(self.driver.kernel,'BleakClient',return_value=client),\
             patch.object(self.driver.kernel,'linked',new=AsyncMock(return_value=object())),\
             patch.object(worker.host.access,'getter',new=AsyncMock(return_value=(1).to_bytes(4,'little'))):
            with self.assertRaises(RuntimeError):await self.driver.connect()
        self.assertFalse(self.driver.record.get('identity_verified',False))

    async def test_job_directory_and_claim_are_distinct_from_consumed_historical_paths(self):
        for mode in ('diagnostic','restore'):
            self.assertNotEqual(self.driver.kernel.claim('diagnostic'),worker.host.claim(mode))
            self.assertNotEqual(self.driver.kernel.claim('diagnostic'),worker.host.accepted.claim(mode,'detached'))
        with self.assertRaises(FileExistsError):worker.FixedFirmwareDriver(self.driver.job)
        with self.assertRaises(RuntimeError):self.driver.kernel.claim('restore')

    async def test_complete_adapter_flow_produces_independently_accepted_fixed_pair_proof(self):
        driver=self.driver;kernel=driver.kernel
        async def linked(client,spec,record):
            session=type('Session',(),{'spec':spec,'client':client,'channel':7,'login':0,
                'prepare_request':lambda self,value:value,'rpc':AsyncMock(return_value=(0,b'')),
                'clear_once':AsyncMock(return_value=(0,b''))})()
            async def auth(_):session.login=2
            async def service(major,minor):
                if (major,minor)==(4664,15):session.login=0;return b''
                assert (major,minor)==(4664,0)
                return bytes([session.login])
            session.authenticate_service=auth;session.service=service
            await fresh(session,record);return session
        async def fresh(session,record):
            record.update(live_queries=fixtures.queries(),power_measurement_utc=worker.now(),
                stopped_state=2,active_error=0,driver_owner=0,pin_required=0,power_mode=1)
            record.setdefault('no_keypad_state_checks',[]).append({'login_level':session.login})
        async def getter(session,major,minor):
            if (major,minor)==(4698,10):return (123456789).to_bytes(4,'little')
            if (major,minor)==(4664,0):return bytes([session.login])
            row=next(row for row in self.declared['methods'] if row['operation']==[major,minor])
            return int(row['gate'].get('equals',69)).to_bytes(row['outputs'][0][2],'little')
        async def image(session,content,record,field,persist):record[field]=fixtures.blocks(content);persist()
        async def files(session,contents,record):
            record['file_readbacks']=[{'name':name,'bytes':len(raw),'sha256':worker.sha256(raw).hexdigest()} for name,raw in contents.items()]
        async def observe(run,baseline,record,persist):
            assert baseline==10
            name='LogMultiFile/debug_11.log.gzip';raw=gzip.compress(b'fixture /InstallerResult.c/109/ normal start\n')
            (run/name.replace('/','__')).write_bytes(raw)
            record.update(stable_version_checks=12,downloaded_logs=[{'name':name,'bytes':len(raw),'sha256':worker.sha256(raw).hexdigest()}]);persist()
        clients=[]
        def client(*args,**kwargs):
            value=type('Client',(),{'__aenter__':AsyncMock(),'__aexit__':AsyncMock(),'write_gatt_char':AsyncMock()})()
            clients.append(value);return value
        with patch.object(kernel,'no_debugger'),patch.object(kernel.startup,'pico_absent'),\
             patch.object(kernel,'BleakClient',new=client),patch.object(kernel,'linked',new=linked),\
             patch.object(worker.host.access,'getter',new=getter),patch.object(kernel,'fresh_status',new=fresh),\
             patch.object(kernel.startup,'listing',new=AsyncMock(return_value=[{'path':'LogMultiFile/debug_10.log.gzip'}])),\
             patch.object(kernel,'fingerprint_image',new=image),patch.object(kernel,'verify_files',new=files),\
             patch.object(kernel,'preflight',new=AsyncMock()),patch.object(kernel.startup,'close',new=AsyncMock()),\
             patch.object(kernel.startup,'observe',new=observe):
            for phase in PHASES:await getattr(driver,phase)()
            await driver.close();result=driver.result()
        accepted=validate_result(driver.job,result)
        self.assertEqual(accepted['verified_image_sha256'],self.spec['after_sha'])
        self.assertEqual(len(result['before_blocks']),128);self.assertEqual(len(result['after_blocks']),128)
        self.assertEqual(len(clients),2)
        self.assertTrue((driver.run/'activation-attempt.json').is_file())
        self.assertTrue((driver.run/'stage-retirement-attempt.json').is_file())


class EntrypointTests(unittest.TestCase):
    def test_offline_default_and_invalid_handoff_never_open_job_database_or_hardware(self):
        with patch.object(worker.host,'preparation'),patch.object(worker.checks,'local_packages'),\
             patch.object(worker,'Store',side_effect=AssertionError('owner DB access')),\
             patch.object(worker,'FixedFirmwareDriver',side_effect=AssertionError('hardware driver')):
            self.assertEqual(worker.main([]),0)
            with self.assertRaises(ValueError):worker.main(['--execute','--job','invalid','--source-sha256','wrong'])
            with self.assertRaises(RuntimeError):worker.main(['--execute','--job',str(uuid4()),'--source-sha256','wrong'])
            digest=worker.sha256(Path(worker.__file__).read_bytes()).hexdigest()
            with patch.object(worker.sys,'stdin',io.StringIO('{"lease":"short"}\n')):
                with self.assertRaises(RuntimeError):worker.main(['--execute','--job',str(uuid4()),'--source-sha256',digest])


if __name__=='__main__':unittest.main(verbosity=2)
