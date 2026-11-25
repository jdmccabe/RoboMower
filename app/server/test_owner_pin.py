"""Owner PIN storage is opt-in, encrypted and bound to one exact mower."""
from copy import deepcopy
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from .credentials import CredentialError
from .owner_pin import OwnerPinVault
from .test_map_locations import snapshot


class OwnerPinTests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory(dir=Path(__file__).resolve().parents[1]/'private/test-workspaces');self.addCleanup(temp.cleanup)
        self.root=Path(temp.name);self.calls=[]
        def protect(data,decrypt=False,*,purpose):
            self.calls.append((decrypt,purpose))
            return bytes(value^0xa5 for value in data)
        self.vault=OwnerPinVault(self.root,protect=protect);self.mower=snapshot()

    def test_saved_pin_is_encrypted_and_status_does_not_decrypt(self):
        self.assertIsNone(self.vault.load(self.mower));self.assertFalse(self.vault.status(self.mower)['saved'])
        self.vault.save(self.mower,'8642')
        files=list(self.root.glob('*.dpapi'));self.assertEqual(len(files),1)
        raw=files[0].read_bytes();self.assertNotIn(b'8642',raw);self.assertNotIn(b'"pin"',raw)
        calls=len(self.calls)
        self.assertTrue(self.vault.status(self.mower)['saved']);self.assertEqual(len(self.calls),calls)
        self.assertEqual(self.vault.load(self.mower),'8642')
        self.assertEqual(self.calls,[(False,'RoboMower native owner PIN'),(True,'RoboMower native owner PIN')])

    def test_another_serial_or_mower_cannot_use_the_saved_pin(self):
        self.vault.save(self.mower,'8642')
        changed=deepcopy(self.mower);changed['mower']['serial_number']=1
        self.assertFalse(self.vault.status(changed)['saved'])
        with self.assertRaises(CredentialError):self.vault.load(changed)
        changed['mower']['id']='another-mower'
        self.assertIsNone(self.vault.load(changed))
        self.assertEqual(len(self.calls),1)

    def test_invalid_pin_and_corrupt_box_do_not_leak_secret_values(self):
        for pin in (8642,'864','８６４２','8642\n'):
            with self.assertRaises(ValueError):self.vault.save(self.mower,pin)
        self.vault.save(self.mower,'8642')
        path=next(self.root.glob('*.dpapi'));box=json.loads(path.read_text());box['protected_data']='invalid'
        path.write_text(json.dumps(box))
        self.assertFalse(self.vault.status(self.mower)['saved'])
        with self.assertRaises(CredentialError) as caught:self.vault.load(self.mower)
        self.assertNotIn('8642',str(caught.exception))

    def test_forget_is_limited_to_the_selected_mower(self):
        other=deepcopy(self.mower);other['mower']['id']='another-mower'
        self.vault.save(self.mower,'8642');self.vault.save(other,'3579')
        self.vault.forget(self.mower)
        self.assertIsNone(self.vault.load(self.mower));self.assertEqual(self.vault.load(other),'3579')
        self.assertEqual(len(list(self.root.glob('*.dpapi'))),1)

    @unittest.skipUnless(os.name=='nt','Windows current-user DPAPI is unavailable.')
    def test_native_windows_encrypt_decrypt_round_trip_uses_only_fake_pin(self):
        vault=OwnerPinVault(self.root)
        vault.save(self.mower,'8642')
        self.assertEqual(vault.load(self.mower),'8642')
        self.assertNotIn(b'8642',next(self.root.glob('*.dpapi')).read_bytes())
