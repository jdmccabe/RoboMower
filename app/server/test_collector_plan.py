"""Offline receiver activation: independent proof,immutable images,atomic plan."""
from copy import deepcopy
from hashlib import sha256
import json
import unittest
from unittest.mock import patch
from . import collector_http as http
from . import collector_plan as plan
from . import test_collector_http as fixtures
protect=fixtures.protect
from .collector_link import VERSION

class CollectorPlanTests(unittest.TestCase):
    setup_plan=fixtures.HttpReceiverTests.setup_plan
    def setUp(self):
        fixtures.HttpReceiverTests.setUp(self);self.setup_plan()
        self.old_plan=(self.root/http.PLAN).read_bytes();self.old_image=self.image
        image=bytearray(self.image);image[0x100000]^=1;self.next_image=bytes(image);self.next_sha=sha256(self.next_image).hexdigest()
        self.addCleanup(patch.stopall);patch.object(http,'FRAMED_CLIENT_IMAGE_SHA',self.next_sha).start()
        self.receipt=dict(status='OWNER_NETWORK_STATUS_READ_ONLY_CAPTURED',hardware_contacted=True,
            pin_requests=0,ack_requests=0,firmware_requests=0,settings_requests=0,motion_requests=0,
            blocks=[dict(offset=off,sha256=sha256(self.next_image[off:off+0x4000]).hexdigest()) for off in range(0,0x200000,0x4000)],
            transport=dict(queries=[dict(name='node_version',result=0,text=VERSION.decode()),dict(name='serial',result=0,value=self.profile.serial)]),
            network=dict(magic=0x31544852,version=2),link_close_verified=True)
    def activate(self,receipt=None,expected=None):
        return plan.activate(self.root,self.next_image,self.receipt if receipt is None else receipt,self.digest if expected is None else expected,protect=protect)
    def test_complete_readback_activates_one_atomic_plan_and_preserves_profile_and_old_image(self):
        profile=(self.root/'receiver.dpapi').read_bytes();result=self.activate();p,image,doc=http.load_plan(self.root,protect=protect)
        self.assertTrue(result['activated']);self.assertFalse(result['already_active'])
        self.assertEqual(doc['version'],2);self.assertEqual(image,self.next_image)
        self.assertEqual((self.root/http.IMAGE).read_bytes(),self.old_image)
        self.assertEqual((self.root/'receiver.dpapi').read_bytes(),profile)
        old=json.loads(self.old_plan)
        for key in ['device','serial','peer','port']:self.assertEqual(doc[key],old[key])
    def test_missing_or_changed_image_blocks_never_change_the_plan(self):
        for mode in ['missing','digest','offset']:
            receipt=deepcopy(self.receipt)
            if mode=='missing':receipt['blocks'].pop()
            elif mode=='digest':receipt['blocks'][5]['sha256']='0'*64
            else:receipt['blocks'][5]['offset']+=1
            with self.assertRaises(ValueError):self.activate(receipt)
            self.assertEqual((self.root/http.PLAN).read_bytes(),self.old_plan)
    def test_wrong_identity_or_old_diagnostic_schema_never_change_the_plan(self):
        for mode in ['serial','version','schema']:
            receipt=deepcopy(self.receipt)
            if mode=='serial':receipt['transport']['queries'][1]['value']+=1
            elif mode=='version':receipt['transport']['queries'][0]['text']='another version'
            else:receipt['network']['version']=1
            with self.assertRaises(ValueError):self.activate(receipt)
            self.assertEqual((self.root/http.PLAN).read_bytes(),self.old_plan)
    def test_mutating_or_unclosed_or_failed_receipt_is_rejected(self):
        for field,value in [('status','FAILED'),('link_close_verified',False),('hardware_contacted',False),('pin_requests',1),('settings_requests',1),('firmware_requests',1),('motion_requests',1),('ack_requests',1)]:
            receipt=deepcopy(self.receipt);receipt[field]=value
            with self.assertRaises(ValueError):self.activate(receipt)
            self.assertEqual((self.root/http.PLAN).read_bytes(),self.old_plan)
    def test_expected_previous_digest_prevents_replacing_a_changed_plan(self):
        with self.assertRaises(ValueError):self.activate(expected='0'*64)
        self.assertEqual((self.root/http.PLAN).read_bytes(),self.old_plan)
    def test_interrupted_switch_keeps_old_plan_loadable_and_retry_is_data_only(self):
        with patch.object(plan.os,'replace',side_effect=OSError('Synthetic PC interruption')):
            with self.assertRaises(OSError):self.activate()
        self.assertEqual(http.load_plan(self.root,protect=protect)[1],self.old_image)
        self.assertTrue(self.activate()['activated'])
        self.assertFalse(list(self.root.glob('native-plan-*.tmp')))
    def test_repeated_activation_is_idempotent_and_keeps_backup_and_image_bytes(self):
        self.activate();before=(self.root/http.PLAN).read_bytes()
        self.assertTrue(self.activate()['already_active']);self.assertEqual((self.root/http.PLAN).read_bytes(),before)
        backups=list(self.root.glob('native-plan-before-*.json'));self.assertEqual(len(backups),1)
        self.assertEqual(backups[0].read_bytes(),self.old_plan)
    def test_conflicting_immutable_image_is_not_overwritten(self):
        name=self.root/('native-framed-image-'+self.next_sha+'.bin');name.write_bytes(b'wrong')
        with self.assertRaises(ValueError):self.activate()
        self.assertEqual(name.read_bytes(),b'wrong');self.assertEqual((self.root/http.PLAN).read_bytes(),self.old_plan)

class ReconnectImageAdmissionTests(unittest.TestCase):
    setup_plan=CollectorPlanTests.setup_plan
    setUp=CollectorPlanTests.setUp
    activate=CollectorPlanTests.activate
    def test_pull_image_requires_independent_readback(self):
        with patch.object(http,'FRAMED_CLIENT_IMAGE_SHA','f'*64),patch.object(http,'FRAMED_PULL_IMAGE_SHA',self.next_sha):
            incomplete=deepcopy(self.receipt)
            incomplete['blocks'].pop()
            with self.assertRaises(ValueError):self.activate(incomplete)
            self.assertEqual((self.root/http.PLAN).read_bytes(),self.old_plan)
            self.assertTrue(self.activate()['activated'])
    def test_reviewed_reconnect_digest_uses_the_same_complete_activation_gates(self):
        with patch.object(http,'FRAMED_CLIENT_IMAGE_SHA','f'*64),patch.object(http,'FRAMED_RECONNECT_IMAGE_SHA',self.next_sha):
            self.assertTrue(self.activate()['activated'])
            self.assertEqual(http.load_plan(self.root,protect=protect)[2]['image_sha256'],self.next_sha)
    def test_unknown_digest_cannot_activate_even_with_matching_block_receipt(self):
        with patch.object(http,'FRAMED_CLIENT_IMAGE_SHA','f'*64),patch.object(http,'FRAMED_RECONNECT_IMAGE_SHA','e'*64):
            with self.assertRaises(ValueError):self.activate()
        self.assertEqual((self.root/http.PLAN).read_bytes(),self.old_plan)

if __name__=='__main__':unittest.main(verbosity=2)
