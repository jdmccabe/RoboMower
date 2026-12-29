"""Exact artifacts, real job journal, fake BLE radio. No hardware or user PIN."""
import asyncio
from functools import lru_cache
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import app_pull_worker as worker
import app_pull_observation as observation
from test_native_delivery_install import Radio, ready

install = worker.install


class Peer(Radio):
    services=SimpleNamespace(get_characteristic=lambda _:SimpleNamespace(properties=['write']))
    is_connected=True

    async def __aenter__(self):
        return self

    async def __aexit__(self,*_):
        pass

    async def start_notify(self,_,callback):
        self.session=callback.__self__

    async def stop_notify(self,*_):
        pass

    async def rpc(self,op,data):
        if op==install.RETIRE:
            return 0,b''
        if op==(4664,15):
            self.state['level']=0
            return 0,b''
        reply=await super().rpc(op,data)
        if op==install.owner.CYCLE:
            self.state=ready()
        return reply


class AppPullTests(unittest.IsolatedAsyncioTestCase):
    loop_factory=asyncio.SelectorEventLoop

    @classmethod
    def setUpClass(cls):
        cls.item=worker.host.release.bundle('diagnostic')

    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.jobs=worker.FirmwareJobs(worker.Store(self.root/'observations.sqlite3'))
        self.peer=Peer(self.item)
        self.peer.native_files.data={n:bytearray(self.item['files'][n]) for n in worker.spec.RETAINED}
        profile=SimpleNamespace(serial=install.owner.SERIAL,mower_id='fixture')
        self.enterContext(patch.object(worker,'checked_pair',return_value=(self.item,profile)))
        self.enterContext(patch.object(worker,'PRIVATE',self.root))
        self.enterContext(patch.object(worker.host.package,'PRIVATE',self.root))
        self.enterContext(patch.object(install,'BleakClient',return_value=self.peer))
        self.enterContext(patch.multiple(install,FixedPackageFiles=install.FixedPackageFiles,
                                         transfer=install.transfer,save=install.save))
        import native_delivery_install as fake_model
        self.enterContext(patch.object(fake_model,'model',lru_cache(maxsize=1)(fake_model.model)))
        sleep=asyncio.sleep
        self.enterContext(patch.object(asyncio,'sleep',lambda _:sleep(0)))

    async def prepare(self):
        run=self.root/'execution'/'test'
        run.mkdir(parents=True)
        item=self.item
        record=dict(mode='diagnostic',started_at=install.now(),before_sha256=item['before_sha256'],
                    after_sha256=item['after_sha256'],release_sha256=item['release_sha256'],
                    stage_may_have_been_sent=False,cycle_may_have_been_sent=False)
        await install.capture(run,record,item,None)
        record['finished_at']=install.now()
        path=run/'result.json'
        worker.save(path,record)
        job=worker.review(self.jobs,path)
        with self.assertRaises(Exception):
            worker.review(self.jobs,path)
        claim=self.jobs.reserve(job,0,safe_space=True,pico_detached=True,keep_stopped=True)
        return job,claim['lease']

    async def test_exact_signed_pair_full_flow_and_no_replay(self):
        job,lease=await self.prepare()
        result=await worker.execute(self.jobs,job,lease,'1234')
        self.assertEqual(result['status'],'verified',result['phase'])
        self.assertEqual(tuple(result['steps']),worker.spec.PHASES)
        self.assertEqual(result['steps']['sources']['checked'],532992)
        self.assertEqual(result['steps']['sources']['written'],266496)
        record=json.loads((self.root/'execution'/job/'result.json').read_bytes())
        self.assertEqual(set(record['transfer']['created']),set(self.item['files'])-set(worker.spec.RETAINED))
        self.assertEqual(self.peer.operations[install.owner.CYCLE],1)
        self.assertEqual(self.peer.operations[install.RETIRE],1)
        record['after_blocks'].pop()
        with self.assertRaises(ValueError):
            worker.spec.proof(result,record)
        with self.assertRaises(ValueError):
            await worker.execute(self.jobs,job,lease,'1234')
        self.assertEqual(self.peer.operations[install.STAGE],1)

    async def test_restore_differs_stops_before_writes(self):
        job,lease=await self.prepare()
        self.peer.native_files.data[worker.spec.RESTORE][0]^=1
        result=await worker.execute(self.jobs,job,lease,'1234')
        self.assertEqual((result['phase'],result['status']),('sources','not_activated'))
        self.assertEqual(self.peer.operations[(4826,5)],0)
        self.assertEqual(self.peer.operations[install.STAGE],0)
        self.assertEqual(self.peer.state['level'],0)

    async def test_lost_stage_blocks_another_attempt(self):
        job,lease=await self.prepare()
        self.peer.fault='lost_stage'
        result=await worker.execute(self.jobs,job,lease,'1234')
        self.assertEqual((result['phase'],result['status']),('stage','uncertain'))
        self.assertTrue(self.jobs.busy())
        self.assertEqual(self.peer.operations[install.owner.CYCLE],0)

    async def test_returning_fault_fails_before_login(self):
        job,lease=await self.prepare()
        self.peer.state['error']=161
        result=await worker.execute(self.jobs,job,lease,'1234')
        self.assertEqual(result['status'],'not_activated')
        self.assertEqual(self.peer.operations[(4664,4)],0)

    async def test_acknowledged_restart_can_be_observed_without_replaying_it(self):
        job,lease=await self.prepare()
        with patch.object(install,'observe',side_effect=TimeoutError):
            result=await worker.execute(self.jobs,job,lease,'1234')
        self.assertEqual((result['status'],result['phase']),('uncertain','image'))
        folder=self.root/'execution'/job
        original=(folder/'result.json').read_bytes()
        report=json.loads(original)
        receipt=self.root/'reads'/job
        receipt.mkdir(parents=True)
        after=self.item['after']
        data=dict(job_id=job,started_at=install.now(),status='OWNER_NETWORK_STATUS_READ_ONLY_CAPTURED',
                  hardware_contacted=True,pin_requests=0,ack_requests=0,firmware_requests=0,
                  settings_requests=0,motion_requests=0,link_close_verified=True,
                  transport=report['transport'],network=dict(version=2,magic=0x31544852),before=ready(),
                  blocks=[dict(offset=n,sha256=worker.sha256(after[n:n+16384]).hexdigest())
                          for n in range(0,len(after),16384)])
        worker.save(receipt/'result.json',dict(data,blocks=data['blocks'][:-1]))
        with self.assertRaises(ValueError):
            await observation.resolve(self.jobs,job,'finish')
        self.assertFalse((folder/'observation').exists())
        self.assertEqual(self.peer.operations[install.RETIRE],0)
        worker.save(receipt/'result.json',data)
        await observation.resolve(self.jobs,job,'finish')
        self.assertEqual(self.jobs.get(job)['status'],'verified')
        self.assertEqual((folder/'result.json').read_bytes(),original)
        with self.assertRaises((ValueError,RuntimeError)):
            await observation.resolve(self.jobs,job,'finish')
        for op in ((4664,4),install.STAGE,install.owner.CYCLE,install.RETIRE):
            self.assertEqual(self.peer.operations[op],1)


if __name__=='__main__':
    unittest.main()
