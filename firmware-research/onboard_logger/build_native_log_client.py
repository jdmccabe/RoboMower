"""Build the complete uninstalled native framed logging client; offline only."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import build_native_delivery as common
common.SOURCES=('native_log_client.c','native_delivery.c','native_file.c','native_memory.c','sha256.c','logger.c')
common.HEADERS=('native_delivery.h','native_file.h','upload.h','logger.h')
common.EXPORTS=('rmlt_context_bytes','rmlt_context','rmlt_tick','rmlt_control_step','rmlt_net_event','rmlt_backend_connect','rmlt_backend_dispatch','rmlt_status_get','rmlt_io_open','rmlt_io_close','rmld_init','rmld_context_bytes','rmld_status','rmld_poll','rmld_copy','rmld_acknowledge','rmld_retry')
common.FLASH,common.LIMIT=0x081EC000,0x081EFD00

def build(output,toolchain):
    result=common.build(output,toolchain)
    # Preserve the existing exact-annex candidate/worker format; transport is
    # explicit and qualified independently from the historical HTTP engine.
    result.update(status='UNINSTALLED_NATIVE_HTTP_INTEGRATION_BUILD',transport='native-framed',diagnostic_version=2,
        source_sha256={**result['source_sha256'],Path(__file__).name:sha256(Path(__file__).read_bytes()).hexdigest()},
        stack_usage='\n'.join(p.read_text() for p in Path(output).glob('*.su')),
        limits='Offline build; no installation or field acceptance. Native framed endpoint, same authenticated source and fixed hooks; no HTTP or raw registration.')
    (Path(output)/'manifest.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8',newline='\n')
    return result

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',type=Path,required=True);parser.add_argument('--toolchain',type=Path,required=True)
    args=parser.parse_args();result=build(args.output,args.toolchain);print(json.dumps({k:result[k] for k in ['status','transport','bytes','sha256']}))
