"""New corrected pair through the unchanged ARM/MMIO and archived loader fixtures."""
import importlib.util
from pathlib import Path
import native_autofota_workers as package


def fixture(filename,name):
    spec=importlib.util.spec_from_file_location(name,Path(__file__).with_name(filename))
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    module.package=package
    return module


flash=fixture('test_collector_read_workers.py','_native_auto_flash_checks')
loader=fixture('test_stock_wifi_service_loader.py','_native_auto_loader_checks')
CollectorWorkerTests=flash.CollectorWorkerTests
NativeAutoLoaderTests=loader.StockWifiLoaderTests
