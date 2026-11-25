import json
import os
from pathlib import Path
import tempfile
import unittest

from .credentials import CredentialError, CredentialVault, dpapi


class CredentialTests(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).resolve().parents[1] / 'private' / 'test-workspaces'
        root.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=root)
        self.assertTrue(Path(self.temp.name).resolve().is_relative_to(root.resolve()))
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'login.dpapi'

    def test_saved_file_contains_only_protected_payload_and_can_be_forgotten(self):
        # A reversible fixture tests the file contract; the separate test uses Windows DPAPI.
        def fixture(data, decrypt=False):
            return data[::-1] if decrypt else data[::-1]
        vault = CredentialVault(self.path, protect=fixture)
        self.assertIsNone(vault.load())
        vault.save('example-key', 'do-not-store-plaintext', 'mower-one')
        self.assertTrue(vault.available)
        self.assertNotIn('do-not-store-plaintext', self.path.read_text())
        self.assertNotIn('example-key', self.path.read_text())
        reopened = CredentialVault(self.path, protect=fixture)
        self.assertEqual(reopened.load()['secret'], 'do-not-store-plaintext')
        self.assertEqual(reopened.load()['mower_id'], 'mower-one')
        vault.forget()
        self.assertFalse(vault.available)

    def test_invalid_saved_file_fails_without_echoing_its_contents(self):
        self.path.write_text(json.dumps({'secret':'private-invalid-content'}))
        with self.assertRaises(CredentialError) as error:
            CredentialVault(self.path).load()
        self.assertNotIn('private-invalid-content', str(error.exception))

    @unittest.skipUnless(os.name == 'nt', 'Native Windows DPAPI test')
    def test_native_windows_round_trip_and_encrypted_disk_restart(self):
        protected = dpapi(b'native-dpapi-fixture')
        self.assertNotEqual(protected, b'native-dpapi-fixture')
        self.assertEqual(dpapi(protected, decrypt=True), b'native-dpapi-fixture')
        vault = CredentialVault(self.path)
        vault.save('native-key-fixture', 'native-secret-fixture')
        self.assertNotIn(b'native-secret-fixture', self.path.read_bytes())
        self.assertEqual(CredentialVault(self.path).load()['key'], 'native-key-fixture')
