"""Build and exercise a fixed review package. No live app module reads it."""
from contextlib import contextmanager
import json
import unittest
from unittest.mock import patch

import test_late_offer_release as audit
import test_late_offer_signed_app as signed

app = signed.app
release = audit.release
PACKAGE = release.PRIVATE/'offline-app-binding-v1.json'


def package():
    audit.OfflineReview.setUpClass()
    audit.OfflineReview('test_signed_proofs_and_binding').test_signed_proofs_and_binding()
    update, restore = audit.OfflineReview.items
    require = release.require
    require(update['before_sha256']==app.http.FRAMED_PULL_IMAGE_SHA and
            update['after_sha256'] not in app.http.framed_updates(), 'Baseline admission changed')
    documents = {}
    for mode,item,limit in [('diagnostic',update,532992),('restore',restore,0)]:
        contract = release.pair.contract(mode,audit.SEAL,audit.FILES,app.w.spec.PHASES)
        documents[mode] = dict(installer=contract,write_limit=limit,
            receiver=dict(previous=contract['before_sha256'],target=contract['after_sha256'],
                          blocks=contract['after_blocks'],count=128,version=2))
    record = dict(scope='OFFLINE_REVIEW_ONLY',proof=audit.PROOF,bindings=documents,
                  files={k:app.digest(v) for k,v in update['files'].items()})
    return (json.dumps(record,sort_keys=True,indent=2)+'\n').encode()


def read_binding(data, expected):
    release.require(data==expected, 'Offline binding differs')
    bindings = json.loads(data)['bindings']
    for doc in bindings.values():
        doc['installer']['phases'] = tuple(doc['installer']['phases'])
    return bindings


class PackagedRoundTrip(signed.SignedRoundTrip):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.expected = package()
        cls.bound = read_binding(PACKAGE.read_bytes(),cls.expected)

    @contextmanager
    def direction(self, mode):
        with super().direction(mode) as item:
            doc = self.bound[mode]
            self.assertEqual(app.w.spec.SPEC, doc['installer'])
            with patch.object(app.w.spec,'SPEC',doc['installer']):
                self.assertEqual(app.w.spec.write_limit(),doc['write_limit'])
                yield item

    def switch(self,item):
        plan = self.bound[app.w.spec.mode()]['receiver']
        rows = app.blocks(self.peer.image)
        self.assertEqual(len(rows),plan['count'])
        self.assertEqual(app.fingerprint(rows),plan['blocks'])
        self.assertEqual(app.digest(self.peer.image),plan['target'])
        self.assertEqual(item['before_sha256'],plan['previous'])
        with patch.object(app.http,'framed_updates',return_value=(plan['previous'],plan['target'])):
            super().switch(item)

    def test_binding_rejects_changed_direction_and_missing_evidence(self):
        for key in ('receiver','installer','write_limit'):
            doc = json.loads(self.expected)
            doc['bindings']['restore'][key] = doc['bindings']['diagnostic'][key]
            with self.assertRaises(ValueError):
                read_binding((json.dumps(doc,sort_keys=True,indent=2)+'\n').encode(),self.expected)
        with self.assertRaises(ValueError):
            read_binding(self.expected[:-1],self.expected)
        self.assertFalse(self.peer.operations)


if __name__=='__main__':
    data = package()
    if not PACKAGE.exists():
        with PACKAGE.open('xb') as output:
            output.write(data)
    read_binding(PACKAGE.read_bytes(),data)
    print('Private offline binding',app.digest(data),flush=True)
    unittest.main()
