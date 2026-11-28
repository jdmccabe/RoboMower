"""One-use loopback form/child tests, dummy PIN and fake process only."""
import unittest
import logging_socket_inventory_host as host

legacy=host.package.isolated('test_logging_network_status_form')
legacy.host=host.host
legacy.legacy.update=host.update
class InventoryFormChecks(legacy.legacy.FormTests):pass
class InventoryLaunchChecks(legacy.StatusFormLaunchTests):pass
if __name__=='__main__':unittest.main(verbosity=2)
