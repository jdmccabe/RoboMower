"""Execute the new Paused-aware worker bytes through the unchanged MMIO fixture."""
import importlib.util
from pathlib import Path
import prepare_paused_wifi_service_workers as package

spec = importlib.util.spec_from_file_location('_paused_wifi_flash_fixture', Path(__file__).with_name('test_collector_read_workers.py'))
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)
fixture.package = package
CollectorWorkerTests = fixture.CollectorWorkerTests
