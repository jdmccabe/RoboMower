"""Actual native signature and staging code with the new signed packages."""
from types import SimpleNamespace
import unittest
import survey_logger_package as package
import survey_logger_release as release

legacy=package.isolated('test_native_delivery_staging')
legacy.bundle=SimpleNamespace(assets=package.assets,bundle=release.signed_bundle)


class SurveySignedStageTests(unittest.TestCase):
    test_signature_and_header_last=legacy.SDKTests.test_real_sdk_accepts_exact_ascii196_owner_signature_and_commits_header_last
    test_changed_signature_rejected=legacy.SDKTests.test_changed_signature_rejected_by_real_sdk_before_storage
    test_native_retirement=legacy.SDKTests.test_real_sdk_retirement_propagates_native_erase_failure_and_success
    test_actual_packages=legacy.SDKTests.test_both_actual_signed_release_packages_pass_native_sdk_rsa_and_full_stage
