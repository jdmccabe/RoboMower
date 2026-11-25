"""Bind the retry trace to existing owner-signature and recovery qualifications."""
import argparse
from types import SimpleNamespace
import logging_retry_probe_package as package
import prepare_logging_network_trace as trace

release=package.isolated('native_delivery_bundle')
release.PRIVATE=package.PRIVATE
release.PAIR,release.BUILD,release.RECOVERY=package.PAIR,package.BUILD,package.RECOVERY
release.QUALIFICATION,release.RELEASE,release.SIGNATURES=(package.PRIVATE/n for n in
    ('installer-qualification.json','release.json','release-signatures.json'))
release.TARGET_SHA=package.TARGET_SHA
release.prepare=SimpleNamespace(BASE_SHA=trace.BASE_SHA,SECTORS=package.SECTORS,artifact=trace.artifact)
release.fixture=package.recovery().fixture
release.assets=package.assets
release.SOURCES=release.SOURCES+('logging_network_status_package.py','logging_network_status_host.py',
    'logging_retry_probe_package.py','logging_retry_probe_release.py','logging_retry_probe_host.py',
    'prepare_logging_network_trace.py','onboard_logger/native_network_trace.c','onboard_logger/native_network_status.c',
    'test_logging_retry_probe.py','test_logging_retry_probe_host.py','test_logging_retry_probe_workers.py',
    'logging_retry_probe_recovery.py','test_logging_retry_probe_form.py',
    'native_delivery_ble_complete.py','native_delivery_wifi_upload.py','native_delivery_inspect.py')
assets,bundle,digest,verify_release=package.assets,release.bundle,release.digest,release.verify_release

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('action',choices=('seal','sign','check'));a=p.parse_args()
    r={'seal':release.seal,'sign':release.sign,'check':release.verify_release}[a.action]()
    print(r['status'])
