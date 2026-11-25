"""Inherited one-use loopback form and exact child binding; fake PIN only."""
import unittest
import logging_retry_retained_host as host

legacy = host.package.isolated('test_logging_network_status_form')
legacy.host = host.host.host
legacy.legacy.update = host.update


class RetainedFormChecks(legacy.legacy.FormTests): pass
class RetainedLaunchChecks(legacy.StatusFormLaunchTests): pass


if __name__ == '__main__': unittest.main(verbosity=2)
