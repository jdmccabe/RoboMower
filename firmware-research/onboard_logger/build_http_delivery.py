"""Build the standalone data-only HTTP client; no mower/image/signing access."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import build_native_delivery as common

ROOT=Path(__file__).resolve().parent
common.SOURCES=('http_delivery.c','native_delivery.c','native_file.c','native_memory.c','sha256.c','logger.c')
common.HEADERS=('http_delivery.h','native_delivery.h','native_file.h','upload.h','logger.h')
common.EXPORTS=('rmlh_context_bytes','rmlh_init','rmlh_step','rmlh_stop','rmlh_status',
                'rmld_context_bytes','rmld_init','rmld_status')
common.FLASH,common.LIMIT=0x081E0000,0x081FE000

def build(output,toolchain):
    result=common.build(output,toolchain)
    result.update(status='UNINSTALLED_DATA_ONLY_HTTP_CLIENT_BUILD',
        source_sha256={**result['source_sha256'],Path(__file__).name:sha256(Path(__file__).read_bytes()).hexdigest()},
        stack_usage='\n'.join(p.read_text() for p in Path(output).glob('*.su')),
        limits='Standalone ARM component only. No native socket binding, image patch, signing, installation or field qualification.')
    (Path(output)/'manifest.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',type=Path,required=True);p.add_argument('--toolchain',type=Path,required=True)
    a=p.parse_args();r=build(a.output,a.toolchain)
    print(json.dumps({k:r[k] for k in ('status','bytes','sha256','encryption_added','limits')}))
