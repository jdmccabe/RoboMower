"""Unchanged native SDK/RSA against the exact status and logging restore pair."""
import unittest

import logging_network_status_package as package
import logging_network_status_release as release

legacy=package.isolated('test_native_delivery_staging')
legacy.bundle=release


class StatusSDKTests(legacy.SDKTests):pass


if __name__=='__main__':unittest.main()
