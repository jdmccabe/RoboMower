"""Seal/sign the one fixed owner diagnostic and exact logging restore offline."""
import argparse
from pathlib import Path
from types import SimpleNamespace

import logging_network_status_package as package
import prepare_logging_network_status as status

release=package.isolated('native_delivery_bundle')
release.PRIVATE=package.PRIVATE
release.PAIR,release.BUILD,release.RECOVERY=package.PAIR,package.BUILD,package.RECOVERY
release.QUALIFICATION,release.RELEASE,release.SIGNATURES=(package.PRIVATE/name for name in
    ('installer-qualification-03.json','release-03.json','release-signatures-03.json'))
release.TARGET_SHA=package.TARGET_SHA
release.prepare=SimpleNamespace(BASE_SHA=status.BASE_SHA,SECTORS=package.SECTORS,artifact=status.artifact)
release.fixture=package.recovery().fixture
release.assets=package.assets
release.SOURCES=release.SOURCES+('logging_network_status_release.py','logging_network_status_package.py',
    'logging_network_status_host.py','prepare_logging_network_status.py','onboard_logger/native_network_status.c',
    'test_logging_network_status.py','test_logging_network_status_workers.py','test_logging_network_status_host.py',
    'test_logging_network_status_form.py',
    'test_logging_network_status_staging.py',
    'test_logging_storage_deadlines.py',
    'test_logging_owner_pin_flow.py',
    'native_delivery_ble_complete.py','native_delivery_wifi_upload.py','native_delivery_inspect.py')

assets=package.assets
bundle=release.bundle
digest=release.digest
verify_release=release.verify_release


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('action',choices=('seal','sign','check'))
    args=parser.parse_args()
    result={'seal':release.seal,'sign':release.sign,'check':release.verify_release}[args.action]()
    print(result['status'])
