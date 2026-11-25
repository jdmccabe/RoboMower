from pathlib import Path
import unittest
from unittest.mock import patch

import post_cleanup_radio_install as h
import waited_cached_radio_install as previous


class Scope(unittest.TestCase):
    def test_new_claims_and_same_exact_pair(self):
        runner,kernel=h.host.adapter(Path('.'),{'mode':'diagnostic'})
        old,_=previous.adapter(Path('.'),{'mode':'diagnostic'})
        for mode in ('diagnostic','restore'):
            self.assertNotEqual(runner.claim(mode),old.claim(mode))
            self.assertEqual(runner.bundle(mode,signed=True)['files'],old.bundle(mode,signed=True)['files'])
        self.assertEqual(kernel.PRIVATE,h.host.PRIVATE)

    def test_default_is_offline(self):
        with patch.object(h.host.physical.read,'BleakClient',side_effect=AssertionError('Hardware')):
            self.assertEqual(h.host.main([]),0)


if __name__=='__main__':unittest.main()
