"""Inherited native access-table checks plus the explicit Paused-state delta."""
from pathlib import Path
import unittest

import prepare_paused_wifi_service as variant
import test_stock_wifi_service as prior


class PausedWifiTests(prior.StockWifiServiceTests):
    @classmethod
    def setUpClass(cls):
        cls.candidate = variant.build(prior.BASE)

    def test_frozen_candidate_rejects_paused_but_new_candidate_admits_it(self):
        before = prior.GuardVM(prior.patch.build(prior.BASE))
        after = prior.GuardVM(self.candidate)
        address = variant.SCALARS[0][1]
        before.scalars[address] = after.scalars[address] = 5
        self.assertEqual(before.run(), 5)
        self.assertEqual(after.run(), 0)
        self.assertEqual(len(after.read_calls), 13)

    def test_no_other_native_state_and_no_paused_driver_or_error_is_admitted(self):
        for state in range(256):
            vm = prior.GuardVM(self.candidate)
            vm.scalars[variant.SCALARS[0][1]] = state
            self.assertEqual(vm.run(), 0 if state in (2,5) else 5, state)
        for name, address, expected in variant.SCALARS[1:]:
            for value in (expected ^ 1, 255):
                vm = prior.GuardVM(self.candidate)
                vm.scalars[variant.SCALARS[0][1]] = 5
                vm.scalars[address] = value
                self.assertEqual(vm.run(), 5, (name,value))

    def test_build_preserves_frozen_source_and_module_behavior(self):
        before = prior.patch.source()
        self.assertEqual(variant.build(prior.BASE), self.candidate)
        self.assertEqual(prior.patch.source(), before)
        self.assertEqual(variant.original.digest(Path(prior.patch.__file__).read_bytes()), variant.UPSTREAM_SHA)
        with self.assertRaises(ValueError):
            variant.build(bytes(len(prior.BASE)))


if __name__ == '__main__':
    unittest.main(verbosity=2)
