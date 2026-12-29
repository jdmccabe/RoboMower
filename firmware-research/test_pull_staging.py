"""Use the original offline staging tests on the two exact owner packages."""
import unittest
from types import SimpleNamespace
import pull_logger_package as package
import pull_logger_release as release

legacy = package.isolated('test_native_delivery_staging')
legacy.bundle = SimpleNamespace(assets=package.assets, bundle=release.signed_bundle)


class PullStagingTests(legacy.SDKTests):
    pass
