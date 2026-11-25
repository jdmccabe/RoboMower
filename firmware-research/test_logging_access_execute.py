import unittest
from unittest.mock import patch

import logging_access_execute as h
import native_autofota_install as prior

fixture=prior.isolated('test_cached_radio_install.py','_logging_access_physical_fixture')
fixture.h=h.host
Lifecycle=fixture.Lifecycle


class Scope(unittest.TestCase):
    def test_default_never_contacts_hardware(self):
        with patch.object(h.host.physical.read,'BleakClient',side_effect=AssertionError('Hardware')):
            self.assertEqual(h.main([]),0)

    def test_matching_pair_and_new_claims_retain_strict_startup(self):
        runner,kernel=h.host.adapter(h.host.PRIVATE,{'mode':'diagnostic'})
        self.assertEqual(runner.claim('diagnostic').parent,h.host.PRIVATE)
        self.assertNotEqual(runner.claim('diagnostic'),h.install.host.adapter().claim('diagnostic'))
        self.assertFalse(kernel.config_cycle.accepted({'kind':'UNEXPLAINED_STARTUP_SEQUENCE'}))
        self.assertEqual(runner.bundle('diagnostic',signed=True)['before_sha'],h.install.BASE_SHA)


if __name__=='__main__':unittest.main(verbosity=2)
