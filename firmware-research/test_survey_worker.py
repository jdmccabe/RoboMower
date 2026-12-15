"""Qualify the existing worker against the new exact survey/working pair."""
from hashlib import sha256
import unittest
import test_http_native_workers as fixed


class SurveyWorkerTests(fixed.NativeHttpWorkerTests):
    def test_layout_and_exact_matching_restore_cover_sector7_hooks(self):
        self.assertEqual([r['sector'] for r in self.meta['sectors']], [7, 23])
        self.assertEqual(self.restore[0x1000:0x21000], self.before[0x60000:0x80000])
        self.assertEqual(self.restore[0x21000:], self.before[0x1e0000:])
        self.assertEqual(self.before[:0x1e0000], self.target[:0x1e0000])
        self.assertEqual(self.before[0x1f0400:0x1f0440], self.target[0x1f0400:0x1f0440])

    def test_exact_restore_returns_the_entire_baseline(self):
        vm = fixed.HttpFlashVM(self.restore, self.target)
        self.assertEqual(vm.run(), 'reset')
        self.assertEqual(vm.erases, [0x1e0000])
        self.assertEqual(bytes(vm.cpu.mem_read(fixed.FLASH, 0x200000)), self.before)
        self.assertEqual(sha256(self.before).hexdigest(), '7ce267b0b471e5920c56162b127301aba34d421bc5bd6a5c901d44a7d168d122')


class SurveyLoaderTests(fixed.NativeHttpLoaderTests):
    pass
