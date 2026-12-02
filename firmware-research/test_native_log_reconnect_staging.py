"""Actual native RSA/stage for this complete signed pair; offline only.

The private byte accessor still checks the source seal and both signatures.
Production host actions additionally require this check's immutable receipt.
"""
from types import SimpleNamespace
import unittest
import native_log_reconnect_package as package
import native_log_reconnect_release as release
legacy=package.isolated('test_native_delivery_staging')
legacy.bundle=SimpleNamespace(assets=package.assets,bundle=release._signed_bundle_for_offline_checks)

class NativeLogSignedStageTests(unittest.TestCase):
    test_exact_ascii196_owner_signature_and_header_last=legacy.SDKTests.test_real_sdk_accepts_exact_ascii196_owner_signature_and_commits_header_last
    test_changed_signature_rejected_before_storage=legacy.SDKTests.test_changed_signature_rejected_by_real_sdk_before_storage
    test_native_retirement_failure_and_success=legacy.SDKTests.test_real_sdk_retirement_propagates_native_erase_failure_and_success
    test_both_actual_signed_packages=legacy.SDKTests.test_both_actual_signed_release_packages_pass_native_sdk_rsa_and_full_stage

if __name__=='__main__':unittest.main(verbosity=2)
