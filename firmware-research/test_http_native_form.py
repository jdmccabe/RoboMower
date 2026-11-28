"""One-use local form and child transaction; fake PIN/process only."""
import unittest
import http_native_host as host
legacy=host.package.isolated('test_logging_network_status_form')
legacy.host=host.host
legacy.legacy.update=host.update
class HttpFormChecks(legacy.legacy.FormTests):pass
class HttpLaunchChecks(legacy.StatusFormLaunchTests):pass
if __name__=='__main__':unittest.main(verbosity=2)
