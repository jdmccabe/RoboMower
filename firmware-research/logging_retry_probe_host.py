"""Fixed owner-PIN trace/restore installer; no diagnostic RPC or security override."""
import argparse
from pathlib import Path
import sys
import logging_retry_probe_package as package
import logging_retry_probe_release as release

host=package.isolated('logging_network_status_host')
host.package,host.release=package,release
host.__file__=__file__
host.install.package,host.install.PRIVATE,host.install.__file__=release,package.PRIVATE,__file__
host.update.install,host.update.PRIVATE,host.update.__file__=host.install,package.PRIVATE,__file__
install,update=host.install,host.update

if __name__=='__main__':
    if '--prepare-form' in sys.argv or '--serve-form' in sys.argv:
        p=argparse.ArgumentParser(description=__doc__)
        p.add_argument('--prepare-form',action='store_true');p.add_argument('--serve-form',action='store_true')
        p.add_argument('--mode',choices=('diagnostic','restore'),default='diagnostic')
        p.add_argument('--run',type=Path,required=True);a=p.parse_args()
        if a.prepare_form:update.prepare(a.run,a.mode);print('OWNER_RETRY_TRACE_FORM_PREPARED_NOT_OPENED')
        else:update.serve(a.run)
    else:raise SystemExit(install.main())
