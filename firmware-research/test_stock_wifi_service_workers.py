"""Fresh execution of both new worker payloads with the existing MMIO fixture.

Load the unchanged sector5/23 test implementation in an isolated namespace and
bind only this fixed package pair. Historical test modules remain unchanged.
"""
import importlib.util
from pathlib import Path

import prepare_stock_wifi_service_workers as package


path = Path(__file__).with_name('test_collector_read_workers.py')
spec = importlib.util.spec_from_file_location('_stock_wifi_service_worker_fixture', path)
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)
fixture.package = package
CollectorWorkerTests = fixture.CollectorWorkerTests
