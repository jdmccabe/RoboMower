"""Reuse the tested one-use form and verify this exact diagnostic helper."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch,Mock

import logging_network_status_host as host

legacy=host.package.isolated('test_native_delivery_form')
legacy.update=host.update


class StatusFormTests(legacy.FormTests):pass


class StatusFormLaunchTests(unittest.TestCase):
    def test_form_launches_only_this_helper_and_keeps_pin_out_of_arguments_and_state(self):
        update=host.update;state=dict(update.form.STATE)
        with TemporaryDirectory() as folder:
            execution=Path(folder)/'execution';execution.mkdir()
            (execution/'result.json').write_text('{"status":"OFFLINE_FAKE_HELPER_COMPLETED"}')
            process=Mock();process.wait.return_value=0
            with (patch.object(update,'target',return_value=({'mode':'diagnostic'},execution)),
                  patch.object(update.form,'STATE_FILE',Path(folder)/'form-state.json'),
                  patch.object(host.subprocess,'Popen',return_value=process) as launch):
                try:
                    host.execute_form('1234')
                    command=launch.call_args.args[0]
                    self.assertEqual(command[2],host.__file__)
                    self.assertEqual(command[3:6],['--execute','--mode','diagnostic'])
                    self.assertNotIn('1234',str(command))
                    process.stdin.write.assert_called_once_with('1234\n')
                    process.stdin.close.assert_called_once_with();process.wait.assert_called_once_with(timeout=1800)
                    self.assertEqual(update.form.STATE['phase'],'helper_exited')
                    self.assertNotIn('1234',update.form.STATE_FILE.read_text())
                finally:
                    update.form.STATE.clear();update.form.STATE.update(state)


if __name__=='__main__':unittest.main()
