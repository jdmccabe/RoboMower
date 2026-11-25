"""New unsigned fixed5/23 pair for the Paused-aware guard; no old artifacts edited."""
import argparse
import importlib.util
import json
from pathlib import Path

import prepare_paused_wifi_service as patch
import prepare_stock_wifi_service_workers as common

ROOT, SECTORS = patch.original.ROOT, common.SECTORS


def builder():
    spec = importlib.util.spec_from_file_location('_paused_wifi_pair', common.__file__)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.patch = patch
    original_build = module.build
    def build_pair(mode):
        payload, metadata, before, target = original_build(mode)
        metadata['payload_filename'] = 'cxu-'+module.workers.sha(b'paused-wifi-service-v1/'+mode.encode()+payload)[:16]+'.bin'
        metadata['status'] = 'UNSIGNED_PAUSED_WIFI_SERVICE_WORKER_OFFLINE_ONLY'
        return payload, metadata, before, target
    module.build = build_pair
    return module


def build(mode):
    return builder().build(mode)


def prepare(output):
    result = builder().prepare(output)
    result['status'] = 'UNSIGNED_PAUSED_WIFI_SERVICE_PAIR_OFFLINE_ONLY'
    result['source_sha256'][Path(__file__).name] = common.workers.sha(Path(__file__).read_bytes())
    (output/'manifest.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prepare', type=Path, required=True)
    result = prepare(parser.parse_args().prepare)
    print(json.dumps({'status':result['status'], 'mower_contacted':False,
                      'packages':{mode:{'name':r['payload_filename'],'sha256':r['sha256']} for mode,r in result['packages'].items()}}))
