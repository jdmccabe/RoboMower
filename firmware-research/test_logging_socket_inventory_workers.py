"""Same 5/23 worker, new inventory bytes and unchanged exact restore/data link."""
import unittest
import logging_socket_inventory_package as package
import prepare_logging_socket_inventory as trace

legacy=package.isolated('test_logging_retry_probe_workers')
legacy.package,legacy.trace=package,trace
legacy.legacy.prepare=package.package_adapter()
legacy.legacy.flash.BASE=trace.BASELINE.read_bytes()
legacy.delivery.package,legacy.delivery.status=package,trace
class InventoryWorkerChecks(legacy.RetryProbeWorkerChecks):pass
class InventoryLoaderChecks(legacy.RetryProbeLoaderChecks):pass
class InventoryDeliveryChecks(legacy.RetryProbeDeliveryChecks):pass
if __name__=='__main__':unittest.main(verbosity=2)
