"""Fake owner peer, using the pull logger package without a live connection."""
import unittest
from functools import lru_cache
import pull_logger_host as host

source = (host.package.ROOT / 'test_native_log_reconnect_host.py').read_text()
source = source.replace('import native_log_reconnect_host as host', 'import pull_logger_host as host')
scope = dict(__name__='_pull_host_fixture', __file__=__file__)
exec(compile(source, __file__ + ':owner-fixture', 'exec'), scope)
# The synthetic peer uses the same immutable type dictionary for every reply.
peer = scope['legacy'].install
peer.model = lru_cache(maxsize=1)(peer.model)


class PullInstallerTests(scope['HttpOwnerInstallerChecks']):
    async def test_wrong_image_refused_before_login(self):
        session, radio, record = await self.run_program(scope['target'](), fault='wrong_image')
        self.assertIn('failure', record)
        self.assertFalse(session.login_attempted or session.stage_sent or session.cycle_sent)
        self.assertFalse(set(radio.operations) & host.install.FS)

    async def test_station_fault_blocks_login_and_writes(self):
        state = scope['legacy'].ready()
        state['error'] = 161
        session, radio, record = await self.run_program(scope['target'](), state=state)
        self.assertIn('failure', record)
        self.assertFalse(session.login_attempted or session.stage_sent or session.cycle_sent)
        self.assertFalse(set(radio.operations) & host.install.FS)


class PullBindingTests(scope['HttpBindingChecks']):
    def test_retained_restore_is_exact7_23_and_both_host_layers_share_one_pipeline(self):
        self.assertEqual(host.package.assets('restore')['after'], host.package.INSTALL_BEFORE.read_bytes())
        self.assertIs(host.install.transfer, host.transfer)
        self.assertIs(host.install.package, host.release)
        self.assertIs(host.update.install, host.install)
        self.assertEqual(host.update.__file__, host.__file__)
