"""Build the uninstalled Main112.3 integration; no image/signing/radio access."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import build_native_delivery as common
common.SOURCES=('http_native.c','http_delivery.c','http_raw_sdk.c','native_delivery.c','native_file.c','native_memory.c','sha256.c','logger.c')
common.HEADERS=('http_delivery.h','http_raw_sdk.h','native_delivery.h','native_file.h','upload.h','logger.h')
common.EXPORTS=('rmlt_context_bytes','rmlt_context','rmlt_tick','rmlt_control_step','rmlt_net_event','rmlt_link_event','rmlt_backend_connect','rmlt_backend_dispatch','rmlt_status_get','rmlt_io_open','rmlt_io_connected','rmlt_io_write','rmlt_io_read','rmlt_io_close','rmld_init','rmld_context_bytes','rmld_status')
common.FLASH,common.LIMIT=0x081EC000,0x081EFD00

def build(output,toolchain):
    r=common.build(output,toolchain)
    r.update(status='UNINSTALLED_NATIVE_HTTP_INTEGRATION_BUILD',
        source_sha256={**r['source_sha256'],Path(__file__).name:sha256(Path(__file__).read_bytes()).hexdigest()},
        stack_usage='\n'.join(p.read_text() for p in Path(output).glob('*.su')),
        limits='No patched image, signed install/restore, native-driver timing or hardware qualification. Requires exact preserved bridge and four guarded jump sites.')
    (Path(output)/'manifest.json').write_bytes((json.dumps(r,indent=2)+'\n').encode('utf-8'));return r
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);p.add_argument('--toolchain',type=Path,required=True)
    a=p.parse_args();r=build(a.output,a.toolchain);print(json.dumps({k:r[k] for k in ('status','bytes','sha256','limits')}))
