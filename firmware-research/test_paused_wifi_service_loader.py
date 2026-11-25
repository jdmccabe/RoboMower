"""Archived native loader on this exact new pair; preserve its known SPI limit."""
import importlib.util
from pathlib import Path
import prepare_paused_wifi_service_workers as package

spec = importlib.util.spec_from_file_location('_paused_wifi_loader_fixture', Path(__file__).with_name('test_stock_wifi_service_loader.py'))
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)
fixture.package = package
PausedWifiLoaderTests = fixture.StockWifiLoaderTests
