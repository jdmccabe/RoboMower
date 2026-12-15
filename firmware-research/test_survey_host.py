"""Existing owner pipeline against the new fixed pair, using a fake peer."""
from types import SimpleNamespace
import asyncio
import unittest
import survey_logger_host as host

source=(host.package.ROOT/'test_native_log_reconnect_host.py').read_text()
source=source.replace('import native_log_reconnect_host as host','import survey_logger_host as host')
namespace={'__name__':'_survey_fake_peer','__file__':__file__}
exec(compile(source,__file__+':existing-owner-tests','exec'),namespace)
Base=namespace['HttpOwnerInstallerChecks']


class SurveyHostTests(unittest.IsolatedAsyncioTestCase):
    loop_factory=asyncio.SelectorEventLoop
    run_program=Base.run_program
    test_wrong_image_or_unsafe_state=Base.test_wrong_image_or_unsafe_state_prevents_owner_login_and_all_files
    test_public_pin_on_preflight=Base.test_pin_enabled_public_preflight_never_logs_in_or_writes
    test_normal_owner_login=Base.test_pin_enabled_update_still_requires_the_normal_owner_login

    def test_same_pipeline_and_current_restore(self):
        self.assertIs(host.install,host.host.install)
        self.assertIs(host.update.install,host.install)
        self.assertEqual(host.package.assets('restore')['after'],host.package.INSTALL_BEFORE.read_bytes())
        self.assertNotEqual(host.package.assets('diagnostic')['before'],host.package.assets('diagnostic')['after'])


del Base
