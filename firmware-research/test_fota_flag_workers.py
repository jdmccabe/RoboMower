"""Actual new RAM worker/loader bytes, synthetic MMIO/SPI only."""
import types
from pathlib import Path

import prepare_fota_flag_workers as package
import test_collector_read_workers as flash


class FlagFlashTests(flash.CollectorWorkerTests):
    @classmethod
    def setUpClass(cls):
        cls.payload,cls.metadata,cls.before,cls.target=package.build('diagnostic')
        cls.restore,cls.restore_metadata,_,_=package.build('restore')
        vm=flash.CollectorFlashVM(cls.payload,stop_validated=True)
        assert vm.run()=='validated' and not vm.erases and not vm.programs
        cls.snapshot=vm.validation_snapshot


path=Path(__file__).with_name('test_stock_wifi_service_loader.py')
source=path.read_text()
assert source.count('import prepare_stock_wifi_service_workers as package')==1
source=source.replace('import prepare_stock_wifi_service_workers as package','import prepare_fota_flag_workers as package')
fixture=types.ModuleType('_fota_flag_loader_checks');fixture.__file__=str(path)
exec(compile(source,str(path)+'[fota-flag-worker-bytes]','exec'),fixture.__dict__)
FlagLoaderTests=fixture.StockWifiLoaderTests
