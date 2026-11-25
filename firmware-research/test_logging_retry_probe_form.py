"""One-use loopback form and exact helper launch; dummy PIN and fake child only."""
import unittest
import logging_retry_probe_host as host

legacy=host.package.isolated('test_logging_network_status_form')
legacy.host=host.host
legacy.legacy.update=host.update

class RetryProbeFormChecks(legacy.legacy.FormTests):pass
class RetryProbeLaunchChecks(legacy.StatusFormLaunchTests):pass

if __name__=='__main__':unittest.main(verbosity=2)
