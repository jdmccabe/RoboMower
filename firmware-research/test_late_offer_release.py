"""Independent review of one private offline release. No live app admission."""
import asyncio
from hashlib import sha256
import json
import unittest

import late_offer_release as release
import test_pull_host as mock
from test_late_offer_acceptance import blocks, fingerprint

SEAL = 'fafd2a63baf1e48464c9153369a7b430c0ce7fcedbcc5b9413397cecdb2a6311'
FILES = '9242615c720fbe9e1f8900ba3c93aea16259b7ee062ca0c4174ec7e1727cc050'
PROOF = 'c5e876514eb2a1743642cd5bd2c051f11a21397390d05b0b849301f0c912a30e'


class OfflineReview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        release.require(__debug__ and release.digest(release.RELEASE)==SEAL, 'Different release')
        cls.items = [release.signed(m) for m in ('diagnostic','restore')]

    def test_signed_proofs_and_binding(self):
        meta = json.loads((release.pair.candidate.BUILD/'manifest.json').read_bytes())
        tick = (release.ROOT/'onboard_logger/pull_tick.inc').read_text('ascii')
        self.assertEqual(tick.count('cycle%12u==4u'),1)
        # The original Windows build wrote the temporary include via Path.write_text.
        changed = tick.replace('cycle%12u==4u','cycle%12u-4u<=1u')
        generated = changed.replace('\n','\r\n').encode('ascii')
        self.assertEqual(sha256(generated).hexdigest(),meta['generated_offer_sha256'])
        update, restore = self.items
        self.assertTrue(update['before']==restore['after']==release.pair.candidate.CURRENT.read_bytes())
        self.assertTrue(update['after']==restore['before'] and update['files']==restore['files'])
        hashes = {k:sha256(v).hexdigest() for k,v in update['files'].items()}
        self.assertEqual(fingerprint(hashes),FILES)
        self.assertEqual(len(hashes),4)
        for mode,item in zip(('diagnostic','restore'),self.items):
            contract = release.pair.contract(mode,SEAL,FILES,())
            self.assertEqual(item['name'],contract['payload'])
            for side in ('before','after'):
                self.assertEqual(fingerprint(blocks(item[side])),contract[side+'_blocks'])
        proof, = [p for p in release.PRIVATE.glob('signed-proofs-*/qualification.json')
                  if release.digest(p)==PROOF]
        expected = {}
        for name,count in [('test_late_offer_staging',4),('test_late_offer_signed_app',3)]:
            path = proof.with_name(name+'.txt')
            text = path.read_text()
            self.assertIn(f'Ran {count} tests in ',text)
            self.assertTrue(text.endswith('\nOK\n') and 'skipped=' not in text)
            expected[path.relative_to(release.PRIVATE).as_posix()] = release.digest(path)
        self.assertEqual(json.loads(proof.read_bytes()),dict(
            release_sha256=SEAL,pair_sha256=release.pair.MANIFEST,files=hashes,
            hardware_contacted=False,installed=False,proofs=expected))

    def test_stationary_preflight_both_directions(self):
        trial = mock.PullInstallerTests()

        async def check():
            for index,item in enumerate(self.items):
                for field,value in [('state',2),('state',5),('error',161),('driver',1),
                                    ('battery',24),('state',6),('fota',2),('ready',0),
                                    ('apply',1),('image',None)]:
                    with self.subTest(direction=index,field=field,value=value):
                        state = mock.scope['legacy'].ready()
                        state['pin_required'] = 1
                        if field!='image':
                            state[field] = value
                        accepted = field=='state' and value in (2,5)
                        session,radio,record = await trial.run_program(
                            item,state=state,verify_only=bool(index),pin=None if accepted else '1234',
                            fault='wrong_image' if field=='image' else None)
                        self.assertFalse(session.login_attempted or session.stage_sent or session.cycle_sent)
                        self.assertFalse(set(radio.operations) & mock.host.install.FS)
                        self.assertEqual('failure' not in record,accepted)
                        if accepted:
                            self.assertEqual(record['before_blocks'],blocks(item['before']))
        asyncio.run(check())
