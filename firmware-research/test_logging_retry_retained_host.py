"""Inherited one-shot installer gates with a retained exact restore on fake BLE."""
import asyncio
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import logging_retry_retained_host as host

legacy = host.package.isolated('test_logging_retry_probe_host')
base_radio = legacy.legacy.Radio


class Radio(base_radio):
    services = legacy.SERVICES
    def __init__(self, target, **options):
        super().__init__(target, **options)
        name = host.package.assets('restore')['name']
        for n in (name, name[:-4]+'.sig'):
            self.native_files.data[n] = bytearray(target['files'][n])


class Session(host.host.host.PacedInstallSession):
    def __init__(self, client, item, **options):
        super().__init__(client if client is not None else SimpleNamespace(services=legacy.SERVICES), item, **options)


legacy.legacy.Radio = Radio
legacy.legacy.install = SimpleNamespace(**vars(host.install))
legacy.legacy.install.InstallSession = Session


class RetainedInstallerChecks(legacy.legacy.InstallerTests):
    loop_factory = asyncio.SelectorEventLoop


class BindingChecks(unittest.TestCase):
    def test_host_binds_only_reviewed_transfer_and_exact_restore(self):
        self.assertIs(host.install.transfer, host.retained.transfer)
        self.assertIs(host.install.package.bundle, host.bundle)
        self.assertEqual(host.host.host.__file__, host.__file__)
        self.assertEqual(host.install.__file__, host.update.__file__)

    def test_host_review_rejects_source_and_proof_drift(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            evidence = root/'checks.txt'; evidence.write_text('offline checks passed')
            review = root/'review.json'
            digest = sha256(evidence.read_bytes()).hexdigest()
            doc = dict(sources=host.source_hashes(),
                firmware_release_sha256=host.release.digest(host.release.release.RELEASE),
                status='OFFLINE_RETAINED_RESTORE_HOST_CHECKED_NOT_INSTALLED',
                checks=[dict(path='checks.txt',sha256=digest,exit_code=0)]*2)
            with patch.object(host, 'REVIEW', review), patch.object(host.package, 'PRIVATE', root):
                review.write_text(json.dumps(doc)); host.verify_host()
                doc['sources']['owner_retained_pair_transfer.py'] = '0'*64
                review.write_text(json.dumps(doc))
                with self.assertRaises(RuntimeError): host.verify_host()
                doc['sources'] = host.source_hashes(); review.write_text(json.dumps(doc))
                evidence.write_text('changed')
                with self.assertRaises(RuntimeError): host.verify_host()


if __name__ == '__main__': unittest.main(verbosity=2)
