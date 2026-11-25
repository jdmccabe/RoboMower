"""Completion-only transport and log/classification failure gates; no hardware."""
import unittest
from unittest.mock import AsyncMock, Mock, patch
from pathlib import Path
import tempfile

import paused_wifi_postcheck as host
from ble_status import frame


class Completion(unittest.IsolatedAsyncioTestCase):
    def test_transport_forbids_reinstall_and_restart_and_reuses_filtered_reader(self):
        kernel = host.completion_kernel({})
        session = kernel.PassiveSession(None, {})
        for op in ((4842,1),(4562,0)):
            with self.subTest(op=op), self.assertRaisesRegex(RuntimeError, 'cannot stage or restart'):
                session.prepare_request(frame(1,b'\0\xaf'+host.struct.pack('<HHH',*op,0)))
        self.assertIs(kernel.startup.StartupSession.list_files, host.FastLogSession.list_files)
        self.assertIs(kernel.startup.StartupSession.read_file, host.FastLogSession.read_file)

    async def run_case(self, *, observation_error=False, classified=True, retirement_error=False):
        with tempfile.TemporaryDirectory(dir=host.install.PRIVATE) as temporary:
            run = Path(temporary)
            original = b'preserved original failure'
            (run/'result.json').write_bytes(original)
            record = dict(baseline_log_sequence=12,error='old error',traceback='old trace')
            observe = AsyncMock(side_effect=RuntimeError('listing failed') if observation_error else None)
            async def retire(run, spec, record, persist):
                if retirement_error: raise RuntimeError('image mismatch')
                record.update(stage_retirement_acknowledged=True, final_login_level='00')
            retire_mock = AsyncMock(side_effect=retire)
            kernel = Mock(startup=Mock(observe=observe),config_cycle=Mock(classify=Mock(return_value={'kind':'fixture'}),
                           accepted=Mock(return_value=classified)),verify_and_retire=retire_mock)
            with patch.object(host,'completion_kernel',return_value=kernel):
                result = await host.complete(run,record,{})
            return result,record,retire_mock.await_count,(run/'result.json').read_bytes()==original

    async def test_failed_log_observation_preserves_result_and_stage(self):
        code,record,calls,preserved = await self.run_case(observation_error=True)
        self.assertEqual((code,calls,preserved),(1,0,True))

    async def test_unexplained_startup_cannot_retire(self):
        code,record,calls,preserved = await self.run_case(classified=False)
        self.assertEqual((code,calls,preserved),(1,0,True))

    async def test_image_or_retirement_failure_cannot_promote_result(self):
        code,record,calls,preserved = await self.run_case(retirement_error=True)
        self.assertEqual((code,calls,preserved),(1,1,True))

    async def test_only_success_promotes_result_and_keeps_failure_provenance(self):
        code,record,calls,preserved = await self.run_case()
        self.assertEqual((code,calls,preserved),(0,1,False))
        self.assertEqual(record['original_postcheck_error'],'old error')
        self.assertEqual(record['original_postcheck_traceback'],'old trace')


if __name__ == '__main__':
    unittest.main(verbosity=2)
