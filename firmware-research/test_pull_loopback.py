"""ARM client and PC loopback integration. Synthetic radio identity and source."""
import unittest
from unittest.mock import patch

from test_pull_timing import TimedLogger, package, survey_file
from app.server import collector_http as http
from app.server import test_collector_framed as framed
from app.server import test_collector_http as fixtures


class PullLoopback(unittest.TestCase):
    setUp = fixtures.HttpReceiverTests.setUp
    setup_plan = fixtures.HttpReceiverTests.setup_plan
    wait = fixtures.HttpReceiverTests.wait
    connect = framed.FramedDeliveryTests.connect

    def test_compiled_reader_into_live_loopback_receiver(self):
        target = package.assets('diagnostic')['after']
        self.assertEqual(http.FRAMED_PULL_IMAGE_SHA, package.TARGET_SHA)
        vm = TimedLogger(package.BUILD, target, files={10: survey_file(0), 11: survey_file(12)},
                         device=self.profile.device, key=self.profile.secret, serial=self.profile.serial)
        # Only the simulated peer's identity replies and plan use the
        # synthetic image. VM file callbacks execute on the release image.
        with patch.object(http, 'FRAMED_PULL_IMAGE_SHA', self.digest):
            listener = fixtures.HttpReceiverTests.listener(self)
        self.assertTrue(listener.status()['native_framed_enabled'])
        vm.sample()
        self.assertEqual(vm.status()[6], 1)
        self.assertFalse(vm.work)
        vm.net(0x01f20002, 2)
        vm.control()
        self.assertTrue(self.connect(vm.rpc).closed)
        self.wait(lambda: listener.status()['native_completed'] == 1)
        vm.net(0x01f20005, 0)
        vm.control()
        self.assertEqual(vm.owners(), (0,0,0))
        self.assertEqual(vm.source_status()[5], 11)
        diagnostic = listener.status()['last_native_diagnostic']
        self.assertEqual(diagnostic['hash_replies'], 128)
        self.assertEqual(diagnostic['read_round_trip']['first']['count'], 2)
        self.assertEqual(listener.status()['session_samples'], 24)
        self.assertEqual(max(vm.calls_per_get), 1)
        self.assertFalse(any(in_tick for _,in_tick,_ in vm.work))


if __name__ == '__main__':
    unittest.main()
