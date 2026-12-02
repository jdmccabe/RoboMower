"""Build the terminal/state-ordering correction without changing the accepted client source."""
import argparse,json
from pathlib import Path
from hashlib import sha256
import build_native_log_client as previous
previous.common.SOURCES=('native_log_reconnect.c',)+previous.common.SOURCES[1:]
def build(output,toolchain):
 result=previous.build(output,toolchain)
 result['source_sha256'][Path(__file__).name]=sha256(Path(__file__).read_bytes()).hexdigest()
 result['correction']='No disconnect of idle/terminal sockets;terminal-first retirement;no accepted-operation replay or unproved release.'
 (Path(output)/'manifest.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8',newline='\n')
 return result
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);p.add_argument('--toolchain',type=Path,required=True);a=p.parse_args();r=build(a.output,a.toolchain);print(json.dumps({k:r[k] for k in ['bytes','sha256','diagnostic_version']}))
