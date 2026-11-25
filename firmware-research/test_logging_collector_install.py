"""Reuse qualified admission cases; bind upload reads to the current image."""
import inspect
import textwrap
import unittest
from unittest.mock import AsyncMock, patch

import logging_collector_install as exported
import native_autofota_install as prior

host = exported.host
fixture = prior.isolated('test_native_autofota_install.py', '_logging_collector_install_fixture')
fixture.host = fixture.fixture.host = fixture.fixture.fixture.host = host
AdapterTests = fixture.AdapterTests
PinFreeTests = fixture.PinFreeTests
AdmissionTests = fixture.AdmissionTests
Binding = fixture.Binding
method = 'test_upload_admits_paused_before_image_check_but_rejects_driver_or_operating'
source = textwrap.dedent(inspect.getsource(getattr(AdmissionTests, method)))
anchor = "self.runner.access,'image_check'"
assert source.count(anchor) == 1
namespace = dict(vars(fixture.fixture), host=host)
exec(compile(source.replace(anchor, "self.runner,'current_image_check'"),
             __file__ + ':current_preimage_fixture', 'exec'), namespace)
AdmissionTests = type('AdmissionTests', (AdmissionTests,), {method: namespace[method]})


class CurrentImage(unittest.IsolatedAsyncioTestCase):
    async def test_complete_current_image_required_and_earlier_c1_rejected(self):
        runner = host.adapter()
        image, record = host.workers.before.read_bytes(), {}

        async def current(session, offset):
            return bytes.fromhex(host.sha(image[offset:offset + 0x4000]))

        with patch.object(runner.access.startup, 'keep_awake', new_callable=AsyncMock), \
             patch.object(runner.access.verifier, 'read_fingerprint', side_effect=current):
            await runner.current_image_check(object(), record, 'blocks', lambda: None)
        self.assertEqual(len(record['blocks']), 128)
        self.assertIn('current_image_check', runner.upload.__code__.co_names)
        old = host.workers.patch.access.c1.build(host.workers.patch.native.BASELINE.read_bytes())

        async def stale(session, offset):
            return bytes.fromhex(host.sha(old[offset:offset + 0x4000]))

        with patch.object(runner.access.startup, 'keep_awake', new_callable=AsyncMock), \
             patch.object(runner.access.verifier, 'read_fingerprint', side_effect=stale):
            with self.assertRaisesRegex(RuntimeError, 'current logging support'):
                await runner.current_image_check(object(), {}, 'blocks', lambda: None)
