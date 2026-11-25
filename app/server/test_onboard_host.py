from pathlib import Path
import os
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch, sentinel

from . import onboard_host
from .credentials import CredentialError, dpapi
from .onboard_host import DATABASE, PROFILE_FILE, configure, configured_server, read_profile


class ReceiverHostTests(unittest.TestCase):
    def setUp(self):
        private = Path(__file__).resolve().parents[1] / 'private/test-workspaces'
        private.mkdir(parents=True, exist_ok=True)
        temp = TemporaryDirectory(dir=private)
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        tls = patch.object(onboard_host, 'tls_files', return_value=(sentinel.tls, 'ab' * 32))
        self.tls = tls.start()
        self.addCleanup(tls.stop)

    @staticmethod
    def protect(data, decrypt=False):
        return bytes(byte ^ 0xa5 for byte in data)

    def test_configure_is_exclusive_and_supplies_exact_credential_to_the_receiver(self):
        public = configure(self.root, 'selected-mower', '127.0.0.1', 44025, self.protect)
        profile = read_profile(self.root, self.protect)
        path = self.root / PROFILE_FILE
        original = path.read_bytes()
        self.assertEqual(public['device_id'], profile.device.hex())
        self.assertNotIn(profile.secret.hex(), repr(profile))
        self.assertNotIn(profile.secret.hex().encode(), original)
        self.assertNotIn('secret', public)
        self.assertFalse((self.root / DATABASE).exists(), 'Configuration must not launch the receiver')
        with self.assertRaises(FileExistsError):
            configure(self.root, 'different-mower', '127.0.0.1', 44025, self.protect)
        self.assertEqual(path.read_bytes(), original)
        with patch.object(onboard_host, 'server', return_value=sentinel.receiver) as factory:
            self.assertIs(configured_server(self.root, self.protect), sentinel.receiver)
        bind, port, store, profiles, tls = factory.call_args.args
        self.assertEqual((bind, port, store.path, tls), ('127.0.0.1', 44025, self.root / DATABASE, sentinel.tls))
        self.assertEqual((profiles[profile.device].mower_id, profiles[profile.device].key), ('selected-mower', profile.secret))

    def test_certificate_change_and_non_private_bind_fail_before_listening(self):
        with self.assertRaisesRegex(ValueError, 'private LAN'):
            configure(self.root, 'selected-mower', '0.0.0.0', 44025, self.protect)
        self.tls.assert_not_called()
        configure(self.root, 'selected-mower', '127.0.0.1', 44025, self.protect)
        self.tls.return_value = (sentinel.tls, 'ba' * 32)
        with patch.object(onboard_host, 'server') as factory, self.assertRaisesRegex(ValueError, 'certificate changed'):
            configured_server(self.root, self.protect)
        factory.assert_not_called()
        self.assertFalse((self.root / DATABASE).exists())

    def test_native_profile_is_exclusive_and_persists_serial_without_adding_encryption(self):
        public = onboard_host.configure_native(self.root,'selected-mower',123456,'127.0.0.1',44025,self.protect)
        self.tls.assert_not_called()
        profile = read_profile(self.root,self.protect)
        self.assertEqual((profile.transport,profile.serial),('native-file',123456))
        self.assertEqual(public['device_id'],profile.device.hex())
        self.assertNotIn('secret',public)
        self.assertNotIn(profile.secret.hex(),repr(profile))
        original = (self.root/PROFILE_FILE).read_bytes()
        with self.assertRaises(FileExistsError):
            onboard_host.configure_native(self.root,'other',123456,'127.0.0.1',44025,self.protect)
        self.assertEqual((self.root/PROFILE_FILE).read_bytes(),original)
        with configured_server(self.root,self.protect) as listener:
            self.assertEqual(listener.server_port,44025)
        self.assertTrue((self.root/DATABASE).is_file())

    @unittest.skipUnless(os.name == 'nt', 'Native Windows DPAPI test')
    def test_upload_profile_uses_separate_windows_protection(self):
        configure(self.root, 'selected-mower', '127.0.0.1', 44025)
        profile = read_profile(self.root)
        protected = (self.root / PROFILE_FILE).read_bytes()
        self.assertNotIn(profile.secret.hex().encode(), protected)
        with self.assertRaises(CredentialError):
            dpapi(protected, decrypt=True)


if __name__ == '__main__':
    unittest.main()
