"""Fixed helper/receipt binding and masked local entry; no mower or listener."""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import owner_power_cycle_form as ui


class FormTests(unittest.TestCase):
    def prepare(self, root):
        root = Path(root)
        run = root / 'form'
        run.mkdir()
        (root / 'public-preflight').mkdir()
        (root / 'public-preflight/result.json').write_text(json.dumps(
            dict(status='PUBLIC_OWNER_CYCLE_PREFLIGHT_VERIFIED_NOT_SENT',
                 image_sha256=ui.cycle.IMAGE_SHA, blocks=[{} for _ in range(128)],
                 pin_submitted_once=False, cycle_may_have_been_sent=False)))
        qualified = dict(status='OWNER_OPERATOR_POWER_CYCLE_OFFLINE_QUALIFIED_NOT_LIVE', tests=10,
                         source_sha256={'owner_power_cycle.py': sha256(Path(ui.cycle.__file__).read_bytes()).hexdigest()})
        (root / 'qualification.json').write_text(json.dumps(qualified))
        prepared = dict(helper_sha256=qualified['source_sha256']['owner_power_cycle.py'],
                        form_sha256=sha256(Path(ui.__file__).read_bytes()).hexdigest(),
                        qualification_sha256=sha256((root / 'qualification.json').read_bytes()).hexdigest(),
                        preflight_sha256=sha256((root / 'public-preflight/result.json').read_bytes()).hexdigest())
        (run / 'target.json').write_text(json.dumps(prepared))
        return run

    def test_target_pins_exact_helper_form_qualification_and_public_preflight(self):
        with TemporaryDirectory() as directory, patch.object(ui.cycle, 'PRIVATE', Path(directory)):
            run = self.prepare(directory)
            self.assertEqual(ui.target(run)['helper_sha256'], sha256(Path(ui.cycle.__file__).read_bytes()).hexdigest())
            target = json.loads((run / 'target.json').read_text())
            target['helper_sha256'] = '0' * 64
            (run / 'target.json').write_text(json.dumps(target))
            with self.assertRaises(RuntimeError): ui.target(run)

    def test_used_run_can_never_be_submitted_again(self):
        with TemporaryDirectory() as directory, patch.object(ui.cycle, 'PRIVATE', Path(directory)):
            run = self.prepare(directory)
            (run / 'cycle').mkdir()
            with self.assertRaises(RuntimeError): ui.target(run)

    def test_form_is_masked_and_describes_one_ordinary_restart(self):
        replies = []
        handler = SimpleNamespace(valid_host=lambda: True, path='/' + ui.form.TOKEN,
                                  reply=lambda code, body: replies.append((code, body)))
        with patch.dict(ui.form.STATE, {'phase': 'awaiting_local_input'}, clear=True):
            ui.Handler.do_GET(handler)
        self.assertEqual(replies[0][0], 200)
        self.assertIn('type="password"', replies[0][1])
        self.assertIn('Restart mower once', replies[0][1])
        self.assertIn('no installer, settings or motion command', replies[0][1])
        with patch.dict(ui.form.STATE, {'phase': 'helper_exited'}, clear=True):
            ui.Handler.do_GET(handler)
        self.assertNotIn('<input', replies[1][1])

    def test_pin_is_only_stdin_to_fixed_helper_and_absent_from_saved_state(self):
        with TemporaryDirectory() as directory, patch.object(ui.cycle, 'PRIVATE', Path(directory)):
            run = self.prepare(directory)
            calls = []
            def invoke(command, **kwargs):
                calls.append((command, kwargs))
                (run / 'cycle').mkdir()
                (run / 'cycle/result.json').write_text(json.dumps(dict(status='OPERATOR_POWER_CYCLE_ACKNOWLEDGED_OBSERVATION_PENDING')))
                return SimpleNamespace(returncode=0)
            with patch.object(ui, 'RUN', run), patch.object(ui.subprocess, 'run', invoke), \
                    patch.object(ui.form, 'save_state'), patch.dict(ui.form.STATE, {}, clear=True):
                ui.execute('0456')
                self.assertEqual(ui.form.STATE['phase'], 'helper_exited')
                self.assertNotIn('0456', json.dumps(ui.form.STATE))
            self.assertEqual(calls[0][1]['input'], '0456\n')
            self.assertNotIn('0456', ' '.join(calls[0][0]))
            self.assertEqual(calls[0][0][2], str(ui.cycle.ROOT / 'owner_power_cycle.py'))
            self.assertEqual(calls[0][0][3], '--execute')


if __name__ == '__main__':
    unittest.main()
