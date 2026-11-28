"""Offline build of guarded raw SDK primitives; not an installable image."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import build_native_delivery as common
common.SOURCES=('http_raw_sdk.c',)
common.HEADERS=('http_raw_sdk.h',)
common.EXPORTS=('rmlr_register','rmlr_select','rmlr_send','rmlr_receive','rmlr_close')
common.FLASH,common.LIMIT=0x081E0000,0x081E8000

def build(output,toolchain):
    result=common.build(output,toolchain)
    result.update(status='UNINSTALLED_GUARDED_RAW_SDK_BUILD',
        source_sha256={**result['source_sha256'],Path(__file__).name:sha256(Path(__file__).read_bytes()).hexdigest()},
        stack_usage='\n'.join(p.read_text() for p in Path(output).glob('*.su')),
        limits='Raw link primitives only. Exclusive TCP/backend ownership, task/queue integration, install/recovery and radio qualification are absent.')
    (Path(output)/'manifest.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    return result
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',required=True,type=Path);p.add_argument('--toolchain',required=True,type=Path)
    a=p.parse_args();r=build(a.output,a.toolchain);print(json.dumps({k:r[k] for k in ('status','bytes','sha256','limits')}))
