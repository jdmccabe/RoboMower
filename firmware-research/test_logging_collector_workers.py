"""Fresh complete native worker/loader qualification for the logger pair."""
import logging_collector_workers as package
import native_autofota_workers as prior

flash = prior.isolated('test_collector_read_workers.py', '_logging_collector_flash_fixture')
flash.package, flash.BASE = package, package.before.read_bytes()
parent = flash.CollectorFlashVM


class LoggingFlashVM(parent):
    def __init__(self, payload, image=None, **kwargs):
        super().__init__(payload, flash.BASE if image is None else image, **kwargs)


flash.CollectorFlashVM = LoggingFlashVM
CollectorWorkerTests = flash.CollectorWorkerTests
loader = prior.isolated('test_stock_wifi_service_loader.py', '_logging_collector_loader_fixture')
loader.package = package
LoggingCollectorLoaderTests = loader.StockWifiLoaderTests
