"""Fresh actual worker/loader checks for the exact native owner pair."""
import logging_owner_workers as package
import native_autofota_workers as prior

flash = prior.isolated('test_collector_read_workers.py', '_native_owner_flash_tests')
flash.package, flash.BASE = package, package.before.read_bytes()
parent = flash.CollectorFlashVM


class OwnerFlashVM(parent):
    def __init__(self, payload, image=None, **options):
        super().__init__(payload, flash.BASE if image is None else image, **options)


flash.CollectorFlashVM = OwnerFlashVM


class NativeOwnerWorkerTests(flash.CollectorWorkerTests):
    def test_programs_only_sector5_and23_footer_last_then_exact_reset(self):
        vm = OwnerFlashVM(self.payload)
        self.assertEqual(self.before[0x20000:0x40000], self.target[0x20000:0x40000])
        self.assertEqual(vm.continue_snapshot(self.snapshot), 'reset')
        self.assertEqual(vm.erases, [0x1E0000])
        self.assertEqual(bytes(vm.cpu.mem_read(flash.FLASH, 0x200000)), self.target)
        self.assertEqual(vm.flag(), 0xB6B6)
        self.assertEqual(vm.regs[0x40023C00], 0x705)

    def test_restore_returns_exact_baseline_without_changing_other_sectors(self):
        vm = OwnerFlashVM(self.restore, self.target)
        self.assertEqual(vm.run(), 'reset')
        self.assertEqual(vm.erases, [0x1E0000])
        self.assertEqual(bytes(vm.cpu.mem_read(flash.FLASH, 0x200000)), flash.BASE)


loader = prior.isolated('test_stock_wifi_service_loader.py', '_native_owner_loader_tests')
loader.package = package
NativeOwnerLoaderTests = loader.StockWifiLoaderTests
