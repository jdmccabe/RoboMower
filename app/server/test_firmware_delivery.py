"""Package delivery shares durable ownership, but never receives install authority."""
from copy import deepcopy
import json
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4
from .firmware_executor import execute_job
from .native_lease import NativeFileMutex

from .firmware_jobs import FirmwareJobs,can_close_before_activation
from .firmware_preflight import FirmwarePreflightCache,contract
from .store import Store
from .test_firmware_jobs import NOW
from .test_firmware_preflight import capture
from .test_map_locations import snapshot,SERIAL

NETWORK={'bind':'192.168.1.10','client_ip':'192.168.1.20','port':18443}
STEPS=('preflight','listener','redirect','transfer','restore_endpoint','sources','image','logout')


def proof(job,uploaded=True):
    data=contract();spec=data['packages'][job['mode']]
    blocks=next(image['blocks'] for image in data['images'].values() if image['sha256']==job['expected_before_sha256'])
    return {'job_id':job['id'],'mode':job['mode'],'operation':'wifi_delivery',
        'status':'FIXED_SIGNED_FILES_VERIFIED_NO_INSTALL',
        'identity_verified':True,'identity':{'serial_number':SERIAL,'version':data['version']},
        'expected_before_sha256':job['expected_before_sha256'],'expected_after_sha256':job['expected_before_sha256'],
        'before_blocks':deepcopy(blocks),'after_blocks':deepcopy(blocks),
        'file_readbacks':[{'name':name,**row} for name,row in spec['files'].items()],
        'delivery':'wifi_uploaded' if uploaded else 'already_cached',
        'endpoint_restored':True,'endpoint_original_verified':True,'final_login_level':'00',
        'installer_staged':False,'reset_requested':False,'firmware_program_requests':0,
        'operator_pin_requests_sent':1 if uploaded else 0,'update_connection_requests_sent':1 if uploaded else 0,
        'firewall_removed':True,'listener_stopped':True,
        'lan':{'status':'SIGNED_FILES_UPLOADED_INDEPENDENT_BLE_READBACK_PENDING',
            'expected_mower_identity_matched':True,'lan_signature_sent_once':True,
            'lan_login_level_verified':2,'lan_login_after_logout':0,'retained_files':list(spec['files']),
            'files':[{'name':name,'bytes':row['bytes'],'sha256':row['sha256'],'closed':True,'written':row['bytes']} for name,row in spec['files'].items()]}
            if uploaded else None}


class DeliveryJobsTests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory(dir=Path(__file__).resolve().parents[2]/'app/private/test-workspaces');self.addCleanup(temp.cleanup)
        self.store=Store(Path(temp.name)/'observations.sqlite3');self.jobs=FirmwareJobs(self.store)
        cache=FirmwarePreflightCache(Path(temp.name)/'cache');cache.accept(snapshot(),capture(NOW))
        self.preflight=cache.view(snapshot(),now=NOW+timedelta(seconds=8))

    def review(self,mode='restore',network=None,nonce=None):
        return self.jobs.review(snapshot(),nonce or str(uuid4()),mode,self.preflight,now=NOW+timedelta(seconds=8),
            operation='wifi_delivery',network=network or NETWORK)

    def run_claims(self,job):
        claim=self.jobs.reserve(job['id'],job['revision'],safe_space=True,pico_detached=True,keep_stopped=True,now=NOW+timedelta(seconds=9))
        self.jobs.bind_worker(job['id'],claim['lease'],1234,protocol='fixed-wifi-delivery-phases-v1')
        for phase in STEPS:
            self.jobs.claim_phase(job['id'],claim['lease'],phase);self.jobs.complete_phase(job['id'],claim['lease'],phase)
        return claim['lease']

    def test_restore_files_can_be_delivered_to_baseline_without_installing_restore_image(self):
        job=self.review();self.assertEqual(job['operation'],'wifi_delivery')
        self.assertEqual(job['network'],NETWORK);self.assertEqual(job['expected_before_sha256'],job['expected_after_sha256'])
        lease=self.run_claims(job);result=self.jobs.finish(job['id'],lease,proof(job))
        self.assertEqual(result['status'],'verified');self.assertEqual(result['delivery'],'wifi_uploaded');self.assertFalse(self.jobs.busy())
        self.assertEqual(result['verified_image_sha256'],job['expected_before_sha256'])

    def test_cached_verification_never_claims_that_wifi_ran(self):
        job=self.review('diagnostic');lease=self.run_claims(job)
        result=self.jobs.finish(job['id'],lease,proof(job,False));self.assertEqual(result['delivery'],'already_cached')

    def test_delivery_and_installation_share_one_owner_and_immutable_scope(self):
        job=self.review();other=self.jobs.review(snapshot(),str(uuid4()),'diagnostic',self.preflight,now=NOW+timedelta(seconds=8))
        self.run_claims(job)
        with self.assertRaises(ValueError):self.jobs.reserve(other['id'],0,safe_space=True,pico_detached=True,keep_stopped=True,now=NOW+timedelta(seconds=9))
        with self.assertRaises(ValueError):self.review(nonce=job['id'],network={**NETWORK,'port':18444})
        with self.assertRaises(ValueError):self.jobs.claim_phase(job['id'],'wrong','stage')
        self.assertFalse(can_close_before_activation(self.jobs.get(job['id'])))

    def test_no_public_or_noncanonical_lan_addresses_or_extra_fields(self):
        for network in ({**NETWORK,'bind':'127.0.0.1'},{**NETWORK,'client_ip':'8.8.8.8'},
                {**NETWORK,'client_ip':NETWORK['bind']},{**NETWORK,'port':True},{**NETWORK,'port':80},
                {**NETWORK,'path':'arbitrary.bin'},{**NETWORK,'bind':'192.168.001.010'}):
            with self.subTest(network=network),self.assertRaises(ValueError):self.review(network=network)

    def test_transfer_or_endpoint_uncertainty_cannot_be_closed_as_no_activation(self):
        job=self.review();lease=self.run_claims(job)
        failed=self.jobs.fail(job['id'],lease,'connection_lost');self.assertEqual(failed['status'],'uncertain')
        self.assertTrue(self.jobs.busy());self.assertFalse(failed['can_close_before_activation'])

    def test_failure_report_is_sanitized_durable_and_does_not_resolve_ownership(self):
        from .test_transfer_diagnostics import report
        job=self.review();lease=self.run_claims(job)
        failed=self.jobs.fail(job['id'],lease,'connection_lost',transfer_report=report())
        self.assertEqual(failed['transfer_diagnostics']['last_write']['returned_length'],1799)
        self.assertEqual(failed['status'],'uncertain');self.assertTrue(self.jobs.busy())
        self.assertFalse(failed['can_close_before_activation'])
        self.assertNotIn('private',str(failed));self.assertNotIn(json.dumps('0427'),json.dumps(failed))
        self.assertEqual(FirmwareJobs(Store(self.store.path)).get(job['id'])['transfer_diagnostics'],failed['transfer_diagnostics'])
        again=self.jobs.fail(job['id'],lease,'connection_lost',transfer_report={})
        self.assertEqual(again['transfer_diagnostics'],failed['transfer_diagnostics'])

    def test_success_text_never_substitutes_for_independent_proof(self):
        job=self.review();lease=self.run_claims(job)
        for field,value in (('endpoint_restored',False),('final_login_level','02'),('file_readbacks',[]),
                ('after_blocks',[]),('operator_pin_requests_sent',2),('update_connection_requests_sent',2),
                ('installer_staged',True),('reset_requested',True),('firmware_program_requests',1),
                ('firewall_removed',False),('listener_stopped',False),('lan',None)):
            sample=proof(job);sample[field]=value
            with self.subTest(field=field),self.assertRaises(ValueError):self.jobs.finish(job['id'],lease,sample)
        self.assertEqual(self.jobs.get(job['id'])['status'],'running')


class DeliveryExecutorTests(unittest.IsolatedAsyncioTestCase):
    setUp=DeliveryJobsTests.setUp
    review=DeliveryJobsTests.review

    async def execute(self,fail=None,transfer_report=None):
        job=self.review();path=self.store.path.parent/'native-activity.lock';calls=[];jobs=self.jobs
        claim=jobs.reserve(job['id'],job['revision'],safe_space=True,pico_detached=True,keep_stopped=True,now=NOW+timedelta(seconds=9))
        class Driver:
            def __getattr__(self,name):
                if name not in STEPS:raise AttributeError(name)
                async def step():
                    current=jobs.get(job['id'])
                    assert current['execution_protocol']=='fixed-wifi-delivery-phases-v1'
                    assert current['phase']==name and current['steps'][name]['status']=='claimed'
                    assert not NativeFileMutex(path).acquire()
                    calls.append(name)
                    if fail==name:raise TimeoutError('Simulated uncertain delivery response')
                return step
            async def close(self):calls.append('close')
            def result(self):return proof(job)
            def failure_report(self):return transfer_report
        result=await execute_job(jobs,job['id'],claim['lease'],lambda _:Driver(),path)
        return result,calls

    async def test_actual_runner_binds_delivery_protocol_and_never_calls_install_phases(self):
        result,calls=await self.execute()
        self.assertEqual(result['status'],'verified');self.assertEqual(calls,[*STEPS,'close']);self.assertFalse(self.jobs.busy())

    async def test_runner_keeps_failure_evidence_after_cleanup_without_replaying_transfer(self):
        from .test_transfer_diagnostics import report
        result,calls=await self.execute('transfer',report())
        self.assertEqual(result['status'],'uncertain');self.assertTrue(self.jobs.busy())
        self.assertEqual(result['transfer_diagnostics']['last_write']['offset'],160200)
        self.assertEqual(calls,[*STEPS[:4],'close'])

    async def test_each_delivery_failure_stops_once_and_redirect_claim_retains_ownership(self):
        for index,phase in enumerate(STEPS):
            self.store=Store(self.store.path.parent/(phase+'.sqlite3'));self.jobs=FirmwareJobs(self.store)
            result,calls=await self.execute(phase)
            self.assertEqual(calls,[*STEPS[:index+1],'close'])
            self.assertEqual(result['status'],'not_activated' if index<2 else 'uncertain')
            self.assertEqual(self.jobs.busy(),index>=2)
            self.assertFalse(result['can_close_before_activation'])
