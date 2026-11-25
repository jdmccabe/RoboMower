"""Fresh inherited fixed-pair admission and exact current27ceaa read binding."""
import inspect
import textwrap
import unittest
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, patch

import logging_owner_install as exported
import native_autofota_install as prior

host = exported.host
fixture = prior.isolated('test_native_autofota_install.py', '_native_owner_install_checks')
fixture.host = fixture.fixture.host = fixture.fixture.fixture.host = host
AdapterTests, PinFreeTests = fixture.AdapterTests, fixture.PinFreeTests
AdmissionTests, Binding = fixture.AdmissionTests, fixture.Binding
method = 'test_upload_admits_paused_before_image_check_but_rejects_driver_or_operating'
source = textwrap.dedent(inspect.getsource(getattr(AdmissionTests, method)))
anchor = "self.runner.access,'image_check'"
assert source.count(anchor) == 1
namespace = dict(vars(fixture.fixture), host=host)
exec(compile(source.replace(anchor, "self.runner,'current_image_check'"),
             __file__ + ':current27ceaa', 'exec'), namespace)
AdmissionTests = type('AdmissionTests', (AdmissionTests,), {method: namespace[method]})


class CurrentImage(unittest.IsolatedAsyncioTestCase):
    async def test_native_sources_are_archived_without_loosening_flat_snapshot_names(self):
        self.assertTrue(all('/' not in n and '\\' not in n for n in host.EXTRA_SOURCES))
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / 'native'
            exported.archive_sources(archive)
            for name in exported.NATIVE_NAMES:
                self.assertEqual((archive / name).read_bytes(), (host.ROOT / 'onboard_logger' / name).read_bytes())
            with self.assertRaises(FileExistsError):
                exported.archive_sources(archive)

    async def test_current27ceaa_is_required_and_prior_read_only_image_is_rejected(self):
        runner = host.adapter()
        image = host.workers.before.read_bytes()

        async def fingerprint(_session, offset):
            return bytes.fromhex(host.sha(current[offset:offset + 0x4000]))

        current = image
        with patch.object(runner.access.startup, 'keep_awake', new_callable=AsyncMock), \
             patch.object(runner.access.verifier, 'read_fingerprint', side_effect=fingerprint):
            record = {}
            await runner.current_image_check(object(), record, 'blocks', lambda: None)
            self.assertEqual(len(record['blocks']), 128)
            self.assertIn('current_image_check', runner.upload.__code__.co_names)
            current = (host.ROOT / 'private/logging-access-20261119/packages/diagnostic/target-full.bin').read_bytes()
            with self.assertRaises(RuntimeError):
                await runner.current_image_check(object(), {}, 'blocks', lambda: None)
