"""Bind fixed inventory bytes to owner signature, host and recovery checks."""
import argparse
from types import SimpleNamespace
import logging_socket_inventory_package as package
import prepare_logging_socket_inventory as trace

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
    'logging_socket_inventory_package.py','logging_socket_inventory_release.py','logging_socket_inventory_host.py',
    'logging_socket_inventory_recovery.py','logging_retry_probe_recovery.py',
    'prepare_logging_socket_inventory.py','prepare_logging_network_trace.py',
    'onboard_logger/native_network_slots.c','decode_logging_socket_inventory.py',
    'test_logging_socket_inventory.py','test_decode_logging_socket_inventory.py',
    'test_logging_socket_inventory_host.py','test_logging_socket_inventory_workers.py',
    'test_logging_socket_inventory_form.py','owner_retained_pair_transfer.py','test_owner_retained_pair_transfer.py',
    'native_delivery_ble_complete.py','native_delivery_wifi_upload.py','native_delivery_inspect.py')
assets,bundle,digest,verify_release=package.assets,release.bundle,release.digest,release.verify_release

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('action',choices=('seal','sign','check'));a=p.parse_args()
    print({'seal':release.seal,'sign':release.sign,'check':release.verify_release}[a.action]() ['status'])
