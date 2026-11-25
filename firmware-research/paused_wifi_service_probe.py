"""Explicit Paused-aware public identity probe; offline default, no installer."""
import argparse
import importlib.util
import json
from pathlib import Path

import stock_wifi_service_probe as frozen
from paused_wifi_service_connection import protocol
from paused_wifi_identity_observer import IdentityObserver, network

spec = importlib.util.spec_from_file_location('_paused_wifi_probe_host',frozen.__file__)
host = importlib.util.module_from_spec(spec)
spec.loader.exec_module(host)
host.PRIVATE = host.ROOT/'private/paused-wifi-service-20261114/connection-probe'
host.PLAN,host.PLAN_DIGEST,host.CLAIM = (host.PRIVATE/name for name in ('network-plan.json','network-plan.sha256','attempt.json'))
host.PROOFS = ('docs/verification/paused-wifi-service-preparation-2026-11-14.json',
               'docs/verification/stock-wifi-live-probe-2026-11-12.json',
               'docs/verification/paused-wifi-identity-probe-2026-11-14.json')
host.network,host.VersionObserver = network,IdentityObserver
host.ConnectionSession,host.verify,host.check_connection = protocol.ConnectionSession,protocol.verify,protocol.check_connection
_prepared = host.prepared


def prepared(config):
    result = _prepared(config)
    result['status'] = 'PAUSED_WIFI_PUBLIC_IDENTITY_PROBE_PREPARED_NOT_EXECUTED'
    result['scope'] = 'One fixed-subnet callback, public version and serial only. BLE service auth; no TCP auth, files, firmware, PIN or motion.'
    result['required_image_sha256'] = protocol.IMAGE_SHA
    return result


host.prepared = prepared


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--prepare',action='store_true'); action.add_argument('--execute',action='store_true')
    parser.add_argument('--bind'); parser.add_argument('--client-network'); parser.add_argument('--port',type=int)
    for flag in ('owner-ready','assembled-safe-space','pico-detached'): parser.add_argument('--'+flag,action='store_true')
    args = parser.parse_args(argv)
    if args.prepare:
        result = host.prepared(host.network(args.bind,args.client_network,args.port))
        host.PRIVATE.mkdir(parents=True,exist_ok=True)
        with host.PLAN.open('x',encoding='utf-8') as stream: json.dump(result,stream,indent=2)
        with host.PLAN_DIGEST.open('x',encoding='ascii') as stream: stream.write(host.digest(host.PLAN)+'\n')
        print(result['status'])
    elif args.execute:
        host.require(args.owner_ready and args.assembled_safe_space and args.pico_detached, 'Current owner readiness and detached safe-space setup required')
        host.require(args.bind is args.client_network is args.port is None, 'Execution uses only the sealed network')
        host.execute(host.verified_plan())
    else: print('OFFLINE_PAUSED_WIFI_PUBLIC_IDENTITY_PROBE_NO_ACTION')
    return 0


host.main = main

if __name__ == '__main__':
    raise SystemExit(main())
