"""Local app acceptance with a private scratch journal and in-memory radios only.

The current account's profile is read through its existing local API to check
the two exact images. No secrets are copied to test files. Fake signature
companions exercise transfer size only. No live release or receiver is enabled.
"""
import asyncio
from contextlib import contextmanager
from dataclasses import replace
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

import late_offer_pair as pair
import native_delivery_install as model
import test_app_pull_worker as old
from test_late_offer_acceptance import blocks
from test_owner_package_transfer import files as dummy_files
from test_pull_timing import survey_file
from app.server import collector_http as http, collector_plan as plan, store
from app.server.collector_link import VERSION
from app.server.test_collector_link import NativePeer, FileSource
from app.server.test_collector_delivery import MID, SERIAL, KEY, DEVICE
from app.server.onboard_host import read_profile
from app.server.validation import fingerprint

sys.path.append(str(pair.candidate.ROOT.parent/'app/server/.venv/Lib/site-packages'))
from app.server.service import CompanionService
from fastapi.testclient import TestClient

w, install = old.worker, old.install


def digest(raw):
    return sha256(raw).hexdigest()


class AppRoundTrip(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pair = pair.assets()
        cls.profile = replace(read_profile(w.PRIVATE/'onboard'), mower_id=MID, bind='127.0.0.1')
        cls.files = {}
        fixtures = dummy_files()
        for mode, suffix in [('diagnostic','a'), ('restore','b')]:
            item = cls.pair[mode]
            cls.files[item['name']] = item['payload']
            cls.files[item['name'][:-4]+'.sig'] = fixtures['cxu-'+suffix*16+'.sig']
        cls.file_hash = fingerprint({k:digest(v) for k,v in cls.files.items()})

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=pair.candidate.OUTPUT)))
        self.inbox = self.root/'onboard'
        self.inbox.mkdir()
        self.jobs = w.FirmwareJobs(w.Store(self.root/'observations.sqlite3'))
        self.enterContext(patch.object(w,'PRIVATE',self.root))
        self.enterContext(patch.object(w.host.package,'PRIVATE',self.root))
        self.enterContext(patch.object(model,'model',lru_cache(maxsize=1)(model.model)))
        self.enterContext(patch.object(install,'BleakClient',side_effect=AssertionError('No hardware')))
        self.enterContext(patch.object(http,'read_profile',return_value=self.profile))
        self.enterContext(patch.object(w.host.release,'bundle',side_effect=self.bundle))
        self.enterContext(patch.object(http,'server',side_effect=AssertionError('No sockets')))
        http.commission(self.inbox,self.pair['diagnostic']['before'],http.FRAMED_PULL_IMAGE_SHA,
                        '127.0.0.1',12345 if self.profile.port != 12345 else 12346)
        self.peer = old.Peer(self.bundle('diagnostic'))

    def bundle(self, mode):
        return dict(self.pair[mode],files=self.files.copy(),
                    release_sha256=fingerprint(['offline-only',pair.MANIFEST,self.file_hash]))

    @contextmanager
    def direction(self, mode):
        item = self.bundle(mode)
        contract = pair.contract(mode,item['release_sha256'],self.file_hash,w.spec.PHASES)
        self.peer.target = item
        sleep = asyncio.sleep
        with (patch.object(w.spec,'SPEC',contract),
              patch.object(install,'BleakClient',return_value=self.peer),
              patch.multiple(install,FixedPackageFiles=install.FixedPackageFiles,
                             transfer=install.transfer,save=install.save),
              patch.object(install,'asyncio',wraps=asyncio) as clock):
            clock.sleep = lambda _:sleep(0)
            yield item

    def reserve(self, item):
        run = self.root/'execution'/str(uuid4())
        run.mkdir(parents=True)
        record = dict(mode=w.spec.mode(),started_at=install.now(),stage_may_have_been_sent=False,
                      cycle_may_have_been_sent=False, **{k:item[k] for k in
                      ('before_sha256','after_sha256','release_sha256')})
        asyncio.run(install.capture(run,record,item,None))
        record['finished_at'] = install.now()
        path = run/'result.json'
        w.save(path,record)
        job = w.review(self.jobs,path)
        # Exercise the real application endpoint without starting background
        # services or launching a child. Even the default ASGI store is temporary.
        with patch.object(store,'Store',return_value=self.jobs.store):
            from app.server.main import create_app
        service = CompanionService(self.jobs.store)
        self.addCleanup(service.close)
        service.client = type('Fixture',(),{'close':lambda self:None})()
        service.snapshot = dict(mower=dict(id=MID,serial_number=self.profile.serial))
        service.mowers = [dict(id=MID)]
        launcher = service.firmware_launcher
        request = dict(expected_mower_id=MID,job_id=job,expected_revision=0,
                       safe_space=True,pico_detached=True,keep_stopped=True,pin='1234')
        route = '/api/firmware-jobs/start-logger'
        client = TestClient(create_app(service))
        self.addCleanup(client.close)
        with (patch.object(launcher,'configured',return_value=True),
              patch.object(launcher,'_launch') as handoff):
            self.assertEqual(client.post(route,json=dict(request,keep_stopped=False)).status_code,400)
            handoff.assert_not_called()
            for _ in range(2):
                response = client.post(route,json=request)
                self.assertEqual(response.status_code,202)
                self.assertNotIn('"pin"',response.text)
            handoff.assert_called_once()
            job_info,lease,script,document = handoff.call_args.args
            self.assertEqual((job_info['id'],script.name),(job,'app_pull_worker.py'))
            return job,lease,document['pin']

    def receipt(self,image):
        # Independent readback fixture. Never saved to a live observation path.
        return dict(status='OWNER_NETWORK_STATUS_READ_ONLY_CAPTURED', hardware_contacted=True,
                    pin_requests=0,ack_requests=0,firmware_requests=0,settings_requests=0,motion_requests=0,
                    blocks=blocks(image),transport=dict(queries=[
                        dict(name='serial',value=self.profile.serial,result=0),
                        dict(name='node_version',text=VERSION.decode(),result=0)]),
                    network=dict(magic=0x31544852,version=2),link_close_verified=True)

    def switch(self,item):
        path = self.inbox/http.PLAN
        initial = path.read_bytes()
        before,after = blocks(item['before']),blocks(self.peer.image)
        receipt = self.receipt(self.peer.image)
        def activate(rows):
            return plan.activate(self.inbox,item['after'],dict(receipt,blocks=rows),item['before_sha256'])
        for bad in (before, after[:-1], after[:123]+before[123:124]+after[124:], after[:127]+before[127:]):
            with self.assertRaises(ValueError):
                activate(bad)
            self.assertEqual(path.read_bytes(),initial)
        with patch.object(plan.os,'replace',side_effect=OSError('power loss before plan switch')):
            with self.assertRaises(OSError):
                activate(after)
        self.assertEqual(path.read_bytes(),initial)
        self.assertTrue(http.load_plan(self.inbox)[1] == item['before'])
        self.assertTrue(activate(after)['restart_pc_service_required'])
        self.assertTrue(activate(after)['already_active'])
        self.assertTrue(http.load_plan(self.inbox)[1] == self.peer.image)

    def deliver(self, files, wrong=None):
        # The plan and peer attest the exact image. All data packets use only
        # the standard synthetic identity and key in a disposable database.
        image = http.load_plan(self.inbox)[1]
        peer = NativePeer(self.peer.image, FileSource(files))
        peer.wrong_hash = wrong
        listener = http.CollectorHttpListener(self.inbox)
        profile = http.CollectorProfile(MID,SERIAL,KEY)
        db = http.CollectorStore(self.inbox/http.DATABASE)
        listener.receive_native(peer,profile,image,db,{DEVICE:profile})
        status = listener.status()
        if wrong is not None:
            self.assertFalse(peer.ack_sent)
            self.assertEqual(status['native_completed'],0)
            self.assertFalse(any(op[0] in ((4826,4),(4826,5)) for op in peer.operations))
        else:
            self.assertEqual(status['native_completed'],1,status['last_native_failure'])
            self.assertEqual(status['last_native_diagnostic']['hash_replies'],128)
        with db.connect() as conn:
            return [row[0] for row in conn.execute('SELECT raw FROM collector_files ORDER BY rowid')]

    def test_api_install_interrupted_plan_and_exact_rollback(self):
        first,second,third = [survey_file(i) for i in (0,12,24)]
        self.assertEqual(self.deliver({10:first}),[first])
        self.assertNotIn(pair.candidate.TARGET,http.framed_updates())
        with patch.object(http,'framed_updates',return_value=(*http.framed_updates(),pair.candidate.TARGET)):
            for mode,expected in [('diagnostic',532992),('restore',0)]:
                with self.direction(mode) as item:
                    job,lease,pin = self.reserve(item)
                    if mode == 'restore':
                        # Cut the post-restart connection. Preserve the
                        # original transaction and use read-only inspection.
                        with patch.object(install,'observe',side_effect=TimeoutError):
                            pending = asyncio.run(w.execute(self.jobs,job,lease,pin))
                        self.assertEqual((pending['status'],pending['phase']),('uncertain','image'))
                        original = self.root/'execution'/job/'result.json'
                        raw = original.read_bytes()
                        path = self.root/'reads'/job/'result.json'
                        path.parent.mkdir(parents=True)
                        receipt = dict(self.receipt(self.peer.image),job_id=job,
                                       started_at=install.now(),before=old.ready())
                        w.save(path,dict(receipt,blocks=receipt['blocks'][:-1]))
                        with self.assertRaises(ValueError):
                            asyncio.run(old.observation.resolve(self.jobs,job,'finish'))
                        self.assertEqual(self.peer.operations[install.RETIRE],1)
                        w.save(path,receipt)
                        asyncio.run(old.observation.resolve(self.jobs,job,'finish'))
                        self.assertTrue(original.read_bytes()==raw)
                        result = self.jobs.get(job)
                    else:
                        result = asyncio.run(w.execute(self.jobs,job,lease,pin))
                    self.assertEqual(result['status'],'verified',result['phase'])
                    self.assertEqual(result['verified_image_sha256'],item['after_sha256'])
                    step = result['steps']['sources']
                    self.assertEqual((step['written'],step['checked']),(expected,532992))
                    with self.assertRaises(ValueError):
                        asyncio.run(w.execute(self.jobs,job,lease,pin))
                    self.switch(item)
                    if mode == 'diagnostic':
                        self.assertEqual(self.deliver({11:second},123*16384),[first])
                        self.assertEqual(self.deliver({10:first,11:second}),[first,second])
                    else:
                        self.assertEqual(self.deliver({11:second,12:third}),[first,second,third])
        self.assertTrue(self.peer.image == self.pair['diagnostic']['before'])
        for op in (install.STAGE,install.owner.CYCLE,install.RETIRE):
            self.assertEqual(self.peer.operations[op],2)

    def test_wrong_manifests_or_files_cannot_start(self):
        with self.assertRaises(ValueError):
            pair.check_manifest((pair.candidate.PAIR/'manifest.json').read_bytes()+b' ')
        with self.direction('diagnostic'):
            with patch.dict(w.spec.SPEC,manifest_sha256='0'*64):
                with self.assertRaises((ValueError,RuntimeError)):
                    w.checked_pair()
            for changed in ('release_sha256','name','files','before','after'):
                bad = self.bundle('restore')
                bad[changed] = {} if changed=='files' else b'invalid'
                with patch.object(w.host.release,'bundle',side_effect=[self.bundle('diagnostic'),bad]):
                    with self.assertRaises((ValueError,RuntimeError)):
                        w.checked_pair()
            for name in self.files:
                with self.assertRaises((ValueError,RuntimeError)):
                    w.package_files({**self.files,name:self.files[name][:-1]})
        self.assertFalse(self.peer.operations)

    def test_lost_stage_never_restarts_or_switches_receiver(self):
        with self.direction('diagnostic') as item:
            args = self.reserve(item)
            self.peer.fault = 'lost_stage'
            result = asyncio.run(w.execute(self.jobs,*args))
            self.assertEqual((result['status'],result['phase']),('uncertain','stage'))
            self.assertTrue(self.jobs.busy())
            with self.assertRaises(ValueError):
                asyncio.run(w.execute(self.jobs,*args))
            self.assertEqual(self.peer.operations[install.STAGE],1)
            self.assertEqual(self.peer.operations[install.owner.CYCLE],0)
            self.assertTrue(http.load_plan(self.inbox)[1] == item['before'])


if __name__ == '__main__':
    unittest.main()
