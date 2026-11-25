"""Run the existing fixed-pair admission tests with the exact new signed pair."""
import logging_access_install as host
import native_autofota_install as prior
import unittest
import inspect
import textwrap
from unittest.mock import AsyncMock,patch

host=host.host  # Patch the actual execution namespace, not its export facade.
fixture=prior.isolated('test_native_autofota_install.py','_logging_access_install_fixture')
fixture.host=host
fixture.fixture.host=host
fixture.fixture.fixture.host=host
AdapterTests=fixture.AdapterTests
PinFreeTests=fixture.PinFreeTests
AdmissionTests=fixture.AdmissionTests
Binding=fixture.Binding

# The upload image check is now an explicit C1-bound function in the isolated
# runner. Keep every original admission assertion, changing only its mock site.
method='test_upload_admits_paused_before_image_check_but_rejects_driver_or_operating'
source=textwrap.dedent(inspect.getsource(getattr(AdmissionTests,method)))
anchor="self.runner.access,'image_check'"
assert source.count(anchor)==1
namespace=dict(vars(fixture.fixture),host=host)
exec(compile(source.replace(anchor,"self.runner,'current_image_check'"),
             __file__+'[current-C1-upload-mock]','exec'),namespace)
AdmissionTests=type('AdmissionTests',(AdmissionTests,),{method:namespace[method]})


class CurrentImageBinding(unittest.IsolatedAsyncioTestCase):
    async def test_upload_checks_all_current_c1_blocks_and_rejects_old_baseline(self):
        runner=host.adapter();record={};image=host.workers.before.read_bytes()
        async def current(session,offset):return bytes.fromhex(host.workers.patch.sha(image[offset:offset+0x4000]))
        with patch.object(runner.access.startup,'keep_awake',new_callable=AsyncMock), \
             patch.object(runner.access.verifier,'read_fingerprint',side_effect=current):
            await runner.current_image_check(object(),record,'blocks',lambda:None)
        self.assertEqual(len(record['blocks']),128)
        self.assertIn('current_image_check',runner.upload.__code__.co_names)
        old=host.workers.patch.native.BASELINE.read_bytes()
        async def stale(session,offset):return bytes.fromhex(host.workers.patch.sha(old[offset:offset+0x4000]))
        with patch.object(runner.access.startup,'keep_awake',new_callable=AsyncMock), \
             patch.object(runner.access.verifier,'read_fingerprint',side_effect=stale):
            with self.assertRaisesRegex(RuntimeError,'current C1'):
                await runner.current_image_check(object(),{},'blocks',lambda:None)
