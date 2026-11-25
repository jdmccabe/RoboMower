"""Exact trace target/restore workers, native loader and unchanged saved delivery."""
import unittest
from hashlib import sha256
import logging_retry_probe_package as package
import prepare_logging_network_trace as trace

legacy=package.isolated('test_native_delivery_workers')
legacy.prepare=package.package_adapter()
legacy.flash.BASE=trace.BASELINE.read_bytes()

class RetryProbeWorkerChecks(legacy.NativeDeliveryWorkerTests):
    def test_programs_only_sector5_and23_footer_last_then_exact_reset(self):
        vm=legacy.DeliveryFlashVM(self.payload)
        self.assertEqual(vm.continue_snapshot(self.snapshot),'reset')
        self.assertEqual(vm.erases,[0x1e0000])
        self.assertEqual(bytes(vm.cpu.mem_read(legacy.flash.FLASH,0x200000)),self.target)
        self.assertEqual(vm.flag(),0xb6b6);self.assertEqual(vm.regs[0x40023c00],0x705)
        self.assertEqual(self.target[0x20000:0x40000],trace.BASELINE.read_bytes()[0x20000:0x40000])

    def test_restore_returns_exact_baseline_without_changing_other_sectors(self):
        vm=legacy.DeliveryFlashVM(self.restore,self.target)
        self.assertEqual(vm.run(),'reset');self.assertEqual(vm.erases,[0x1e0000])
        self.assertEqual(bytes(vm.cpu.mem_read(legacy.flash.FLASH,0x200000)),trace.BASELINE.read_bytes())

    def test_restore_returns_the_exact_installed_baseline(self):
        vm=legacy.DeliveryFlashVM(self.restore,self.target)
        self.assertEqual(vm.run(),'reset');self.assertEqual(vm.erases,[0x1e0000])
        self.assertEqual(sha256(bytes(vm.cpu.mem_read(legacy.flash.FLASH,0x200000))).hexdigest(),trace.BASE_SHA)
class RetryProbeLoaderChecks(legacy.NativeDeliveryLoaderTests):pass

delivery=package.isolated('test_logging_network_status_workers')
delivery.package,delivery.status=package,trace
class RetryProbeDeliveryChecks(delivery.StatusImageTests):pass

if __name__=='__main__':unittest.main(verbosity=2)
