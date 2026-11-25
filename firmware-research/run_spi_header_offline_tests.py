"""Offline header-capture native Tcl fault cases and host acceptance checks."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys

import first_write_host as proven
import spi_header_capture_host as host


def main():
    fixtures=host.ROOT/'header-fixtures';fixtures.mkdir(exist_ok=True)
    header=struct.pack('<5I',1,4097,123456,0,24);header+=struct.pack('<I',sum(header))
    for name,data in (('erased.bin',b'\xff'*24),('nonempty.bin',header),('short.bin',bytes(23))):
        path=fixtures/name
        if path.exists():
            if path.read_bytes()!=data:raise ValueError('Existing header fixture changed')
        else:path.write_bytes(data)
    run=host.ROOT/('header-offline-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'));run.mkdir()
    command=[str(proven.EXE),'-s',str(proven.TOOL/'openocd/scripts'),'-s',str(host.BASE),'-c',
        f'set header_test_root {proven.tcl_path(host.ROOT)}; set header_run_root {proven.tcl_path(run)}; source [find test_spi_header_capture.tcl]']
    native=subprocess.run(command,cwd=host.BASE,capture_output=True,timeout=30)
    raw=native.stdout+native.stderr;(run/'openocd.log').write_bytes(raw);log=raw.decode(errors='replace')
    count=log.count('OFFLINE_SPI_HEADER_PASS ')
    result={'status':'STARTED_OFFLINE_ONLY','native_exit_code':native.returncode,'cases':count,'hardware_access':False,'log_sha256':hashlib.sha256(raw).hexdigest()}
    try:
        if native.returncode or count!=15 or 'OFFLINE_SPI_HEADER_TESTS_PASSED_15' not in log:raise ValueError('Native mock cases failed')
        classifications={}
        for name in ('erased','nonempty','read_failure'):
            end=log.index('OFFLINE_SPI_HEADER_PASS '+name);prior=log.rfind('OFFLINE_SPI_HEADER_PASS ',0,end)
            start=log.index('\n',prior)+1 if prior>=0 else 0
            classifications[name]=host.verify(run/name,log[start:end])['classification']
        assert classifications=={'erased':'ERASED_HEADER_NO_VALID_STAGED_INSTALLER','nonempty':'NON_ERASED_HEADER_PRESERVE_BEFORE_OVERWRITE','read_failure':'READ_FAILED_CONTENTS_UNKNOWN'}
        for name in ('wrong_header_pc','short_dump','cleanup_failure'):
            try:host.verify(run/name,'missing completion evidence')
            except ValueError:pass
            else:raise ValueError('Host accepted failed capture')
        result.update(status='OFFLINE_SPI_HEADER_CONTROLLER_AND_HOST_PASSED',classifications=classifications)
    except Exception as error:
        result.update(status='OFFLINE_SPI_HEADER_TESTS_FAILED',error=str(error));print(log)
    (run/'result.json').write_text(json.dumps(result,indent=2));print('RUN_DIRECTORY='+str(run));print(json.dumps(result,indent=2))
    return 0 if result['status']=='OFFLINE_SPI_HEADER_CONTROLLER_AND_HOST_PASSED' else 1


if __name__=='__main__':raise SystemExit(main())
