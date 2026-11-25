"""Fixed job execution cannot replay a phase or lose ownership after staging."""
import asyncio
from copy import deepcopy
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock,patch

from .firmware_executor import execute_job
from .firmware_jobs import FirmwareJobs,PHASES,PHASE_PROTOCOL
from .firmware_preflight import FirmwarePreflightCache,contract
from .native_lease import NativeFileMutex
from .store import Store
from .test_firmware_jobs import NOW
from .test_firmware_preflight import capture
from .test_map_locations import SERIAL,snapshot

ROOT=Path(__file__).resolve().parents[2]


def proof(job):
    declared=contract();spec=declared['packages'][job['mode']]
    image=lambda digest:next(row['blocks'] for row in declared['images'].values() if row['sha256']==digest)
    return {'job_id':job['id'],'mode':job['mode'],'identity_verified':True,
        'identity':{'serial_number':SERIAL,'version':declared['version']},
        'status':'SIGNED_WORKER_TARGET_WIRELESSLY_VERIFIED_OWN_STAGE_RETIRED',
        'expected_before_sha256':spec['before_sha256'],'expected_after_sha256':spec['after_sha256'],
        'before_blocks':image(spec['before_sha256']),'after_blocks':image(spec['after_sha256']),
        'file_readbacks':[{'name':name,**data} for name,data in spec['files'].items()],
        'stage_acknowledged':True,'stage_rpc_result':0,'stage_reply_bytes':0,'restart_frame_transmitted':True,
        'stage_retirement_acknowledged':True,'retirement_rpc_result':0,'retirement_reply_bytes':0,
        'operator_pin_requests_sent':0,'final_login_level':'00','startup_accepted':True,
        'startup_classification':{'kind':'SINGLE_MAIN_START'},'stable_version_checks':12}


class Driver:
    def __init__(self,jobs,job,lock_path,fail=None,invalid=False):
        self.jobs,self.job,self.path=jobs,job,lock_path;self.fail=fail;self.invalid=invalid;self.calls=[];self.closed=0

    async def step(self,phase):
        current=self.jobs.get(self.job['id'])
        assert current['execution_protocol']==PHASE_PROTOCOL,'The real runner did not bind its phase protocol'
        assert current['phase']==phase and current['steps'][phase]['status']=='claimed'
        assert not NativeFileMutex(self.path).acquire(),'Worker lost its OS file lease'
        self.calls.append(phase)
        if self.fail==phase:raise TimeoutError('Simulated lost response')
        if self.fail=='cancel_'+phase:raise asyncio.CancelledError()

    def __getattr__(self,name):
        if name in PHASES:return lambda:self.step(name)
        raise AttributeError(name)

    def result(self):
        data=deepcopy(proof(self.job))
        if self.invalid:data['after_blocks'].pop()
        return data

    async def close(self):self.closed+=1


class ExecutorTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp=TemporaryDirectory(dir=ROOT/'app/private/test-workspaces');self.addCleanup(temp.cleanup)
        self.root=Path(temp.name);self.store=Store(self.root/'observations.sqlite3');self.jobs=FirmwareJobs(self.store)
        self.path=self.root/'native-activity.lock'
        cache=FirmwarePreflightCache(self.root/'preflight');cache.accept(snapshot(),capture(NOW))
        self.preflight=cache.view(snapshot(),now=NOW+timedelta(seconds=8))
        self.clock=patch('app.server.firmware_jobs.utc',return_value=NOW+timedelta(seconds=10));self.clock.start();self.addCleanup(self.clock.stop)

    def reserved(self):
        from uuid import uuid4
        job=self.jobs.review(snapshot(),str(uuid4()),'diagnostic',self.preflight,now=NOW+timedelta(seconds=8))
        claim=self.jobs.reserve(job['id'],job['revision'],safe_space=True,pico_detached=True,keep_stopped=True)
        return claim['job'],claim['lease']

    async def run_job(self,job,lease,**kwargs):
        driver=Driver(self.jobs,job,self.path,**kwargs)
        factory=Mock(return_value=driver)
        result=await execute_job(self.jobs,job['id'],lease,factory,self.path)
        return result,driver,factory

    async def test_success_requires_all_claims_and_independent_result(self):
        job,lease=self.reserved();result,driver,_=await self.run_job(job,lease)
        self.assertEqual(result['status'],'verified');self.assertEqual(driver.calls,list(PHASES));self.assertEqual(driver.closed,1)
        self.assertFalse(self.jobs.busy())
        with NativeFileMutex(self.path):pass
        factory=Mock()
        with self.assertRaises(ValueError):await execute_job(self.jobs,job['id'],lease,factory,self.path)
        factory.assert_not_called()

    async def test_each_failure_stops_without_replay_or_automatic_restore(self):
        for phase in PHASES:
            with self.subTest(phase=phase):
                job,lease=self.reserved();result,driver,_=await self.run_job(job,lease,fail=phase)
                expected='not_activated' if PHASES.index(phase)<2 else 'uncertain'
                self.assertEqual(result['status'],expected)
                self.assertEqual(driver.calls,list(PHASES[:PHASES.index(phase)+1]));self.assertEqual(driver.closed,1)
                self.assertEqual(FirmwareJobs(Store(self.store.path)).get(job['id'])['status'],expected)
                with NativeFileMutex(self.path):pass
                # Use a new isolated journal for the next fault; never clear an unresolved owner.
                self.store=Store(self.root/(phase+'.sqlite3'));self.jobs=FirmwareJobs(self.store)

    async def test_invalid_success_proof_keeps_uncertain_ownership(self):
        job,lease=self.reserved();result,driver,_=await self.run_job(job,lease,invalid=True)
        self.assertEqual(result['status'],'uncertain');self.assertEqual(result['last_error'],'invalid_result')
        self.assertTrue(self.jobs.busy());self.assertEqual(driver.closed,1)

    async def test_busy_file_lease_wrong_token_and_cancelled_job_never_construct_driver(self):
        job,lease=self.reserved();factory=Mock()
        with NativeFileMutex(self.path):
            with self.assertRaises(RuntimeError):await execute_job(self.jobs,job['id'],lease,factory,self.path)
        with self.assertRaises(ValueError):await execute_job(self.jobs,job['id'],'wrong-token',factory,self.path)
        self.jobs.cancel_unstarted(job['id'],self.jobs.get(job['id'])['revision'])
        with self.assertRaises(ValueError):await execute_job(self.jobs,job['id'],lease,factory,self.path)
        factory.assert_not_called()

    async def test_cancel_during_stage_preserves_uncertainty_and_releases_host_lease(self):
        job,lease=self.reserved();driver=Driver(self.jobs,job,self.path,fail='cancel_stage')
        with self.assertRaises(asyncio.CancelledError):
            await execute_job(self.jobs,job['id'],lease,lambda _:driver,self.path)
        self.assertEqual(self.jobs.get(job['id'])['status'],'uncertain');self.assertEqual(driver.closed,1)
        with NativeFileMutex(self.path):pass

    async def test_factory_failure_is_not_activated_and_releases_host_lease(self):
        job,lease=self.reserved()
        result=await execute_job(self.jobs,job['id'],lease,Mock(side_effect=ValueError('source changed')),self.path)
        self.assertEqual(result['status'],'not_activated')
        with NativeFileMutex(self.path):pass
