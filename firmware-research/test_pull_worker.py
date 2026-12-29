"""Exercise the exact update and restore on modeled flash, never on a mower."""
import unittest
from hashlib import sha256

import pull_logger_package as package
import test_http_native_workers as legacy


class PullWorkerTests(legacy.NativeHttpWorkerTests):
    def test_layout_and_exact_matching_restore_cover_sector7_hooks(self):
        self.assertEqual(sha256(self.before).hexdigest(), package.INSTALL_BEFORE_SHA)
        self.assertEqual(sha256(self.target).hexdigest(), package.TARGET_SHA)
        self.assertEqual(self.before[:0x1ec000], self.target[:0x1ec000])
        self.assertEqual(self.before[0x1ef400:0x1fff08], self.target[0x1ef400:0x1fff08])
        self.assertEqual(self.restore[4096:], self.before[0x60000:0x80000] + self.before[0x1e0000:])
        self.assertEqual(self.restore, package.assets('restore')['payload'])
        self.assertEqual(self.payload, package.assets('diagnostic')['payload'])

    def test_exact_restore_returns_the_entire_baseline(self):
        vm = legacy.HttpFlashVM(self.restore, self.target)
        self.assertEqual(vm.run(), 'reset')
        self.assertEqual(vm.erases, [0x1e0000])
        self.assertEqual(bytes(vm.cpu.mem_read(legacy.FLASH, 0x200000)), self.before)


class PullLoaderTests(legacy.NativeHttpLoaderTests):
    pass


if __name__ == '__main__':
    unittest.main()
