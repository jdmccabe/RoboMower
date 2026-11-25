"""Fresh exact C1-to-logging-read worker, loader and reverse-worker execution."""
import logging_access_workers as package
import native_autofota_workers as prior

flash=prior.isolated('test_collector_read_workers.py','_logging_access_flash_fixture')
flash.package=package;flash.BASE=package.before.read_bytes()
parent=flash.CollectorFlashVM


class LoggingFlashVM(parent):
    def __init__(self,payload,image=None,**kwargs):
        super().__init__(payload,flash.BASE if image is None else image,**kwargs)


flash.CollectorFlashVM=LoggingFlashVM
CollectorWorkerTests=flash.CollectorWorkerTests
loader=prior.isolated('test_stock_wifi_service_loader.py','_logging_access_loader_fixture')
loader.package=package
LoggingAccessLoaderTests=loader.StockWifiLoaderTests
