"""Exact image/payload binding and release drift checks; no key signing."""
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import native_delivery_bundle as bundle


class BundleTests(unittest.TestCase):
    def test_both_unsigned_assets_are_bound_to_current_code_and_exact_restore(self):
        diagnostic, restore = (bundle.assets(mode) for mode in ('diagnostic','restore'))
        self.assertEqual(diagnostic['after_sha256'], bundle.TARGET_SHA)
        self.assertEqual(restore['after'], diagnostic['before'])
        self.assertEqual(diagnostic['after'], restore['before'])
        self.assertEqual(len(diagnostic['payload']),266240)
        self.assertEqual(len(restore['payload']),266240)
        bundle.public_key()  # Only the already installed public key, no private access.
        with self.assertRaises(ValueError): bundle.assets('arbitrary')

    def test_asset_tampering_is_refused_before_any_signing_or_transport(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root/'manifest.json').write_bytes((bundle.PAIR/'manifest.json').read_bytes())
            manifest = json.loads((root/'manifest.json').read_bytes())
            for mode in ('diagnostic','restore'):
                path = root/mode; path.mkdir()
                for name in (manifest['packages'][mode]['payload_filename'],'expected-before.bin','target-full.bin'):
                    (path/name).write_bytes((bundle.PAIR/mode/name).read_bytes())
            path = root/'diagnostic'/manifest['packages']['diagnostic']['payload_filename']
            raw = bytearray(path.read_bytes()); raw[-1] ^= 1; path.write_bytes(raw)
            with patch.object(bundle,'PAIR',root):
                with self.assertRaises(ValueError): bundle.assets('diagnostic')


if __name__ == '__main__':
    unittest.main()
