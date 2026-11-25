"""Offline matching recovery controller for the Paused-aware fixed pair."""
import argparse
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import prepare_paused_wifi_service as patch
import prepare_paused_wifi_service_workers as package
import stock_wifi_service_recovery as frozen

ROOT = patch.original.ROOT
DIRECTORY = ROOT/'private/paused-wifi-service-20261114/recovery'


def adapter():
    spec = importlib.util.spec_from_file_location('_paused_wifi_recovery', frozen.__file__)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.patch = patch
    module.package = SimpleNamespace(workers=package.common.workers, __file__=package.__file__)
    module.DIRECTORY = DIRECTORY
    return module


def prepare():
    result = adapter().prepare()
    result['sources'][Path(__file__).relative_to(ROOT).as_posix()] = patch.original.digest(Path(__file__).read_bytes())
    (DIRECTORY/'preparation.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    return result


def check():
    return adapter().check()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_mutually_exclusive_group(required=True)
    commands.add_argument('--prepare',action='store_true')
    commands.add_argument('--check',action='store_true')
    args = parser.parse_args()
    result = prepare() if args.prepare else check()
    print(json.dumps({'status':result['status'],'cases':result.get('cases'),'hardware_access':False}))
    if args.check and result['native_exit_code'] != 0: raise SystemExit(1)
