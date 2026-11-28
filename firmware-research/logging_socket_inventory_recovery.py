"""Reuse the unchanged recovery controller and equal-sector5 fixture adapter."""
import argparse
import logging_socket_inventory_package as package

adapter=package.isolated('logging_retry_probe_recovery')
adapter.package=package
adapter.__file__=__file__
prepare,check=adapter.prepare,adapter.check

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('action',choices=('prepare','check'));a=p.parse_args()
    print({'prepare':prepare,'check':check}[a.action]() ['status'])
