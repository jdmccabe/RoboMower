"""Inspect one interrupted app job with the existing public preflight reader.

Offline by default. Never stages, restarts, authenticates, retires an installer
or releases the unresolved job. The reader itself owns the native OS file lease.
"""
import argparse
import asyncio
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent))
from app.server.commands import request_id
from app.server.firmware_inspection import FirmwareInspections
from app.server.firmware_jobs import FirmwareJobs
from app.server.map_locations import NativeLocationBridge
from app.server.native_lease import NativeFileMutex
from app.server.store import Store
import capture_firmware_preflight as reader

PRIVATE=ROOT.parent/'app/private'
require=reader.require


async def capture(record,path,address,serial):
    await asyncio.wait_for(reader.capture(record,path,address,serial),timeout=100)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute',action='store_true');parser.add_argument('--job');parser.add_argument('--request')
    parser.add_argument('--expected-revision',type=int);parser.add_argument('--source-sha256')
    args=parser.parse_args(argv)
    if not args.execute:
        reader.local_packages();print('OFFLINE_JOB_INSPECTION_READER_NO_HARDWARE_ACCESS');return 0
    request_id(args.job);request_id(args.request)
    require(type(args.expected_revision) is int and args.expected_revision>=0,'A reviewed job revision is required.')
    source_sha=sha256(Path(__file__).read_bytes()).hexdigest()
    require(args.source_sha256==source_sha,'Inspection reader source changed after handoff.')
    store=Store(PRIVATE/'observations.sqlite3');jobs=FirmwareJobs(store);inspections=FirmwareInspections(store)
    with NativeFileMutex(PRIVATE/'native-activity.lock') as guard:
        claim=inspections.begin(args.job,args.request,args.expected_revision,guard,os.getpid())
        if not claim['claimed']:
            print(json.dumps({'inspection_id':args.request,'status':claim['inspection']['status'],'capture_attempted':False}))
            return 0
        job=jobs.get(args.job);raw_path=PRIVATE/'firmware-inspections'/f'{args.request}.json'
        record={'status':'PREPARED_FIRMWARE_PREFLIGHT','schema_sha256':reader.SCHEMA_SHA256,
            'reader_sha256':sha256(Path(reader.__file__).read_bytes()).hexdigest(),'captured_at':reader.now(),
            'identity_verified':False,'local_packages_verified':False,'blocks':[],'keep_alive':[],
            'before':None,'after':None,'identity_after':None}
        owns_raw=False
        try:
            raw_path.parent.mkdir(parents=True,exist_ok=True)
            with raw_path.open('x',encoding='utf-8') as output:json.dump(record,output,indent=2)
            owns_raw=True
            snapshot={'mower':{'id':job['mower_id'],'serial_number':job['serial_number']}}
            config=NativeLocationBridge(ROOT.parent).configuration(snapshot)
            require(config is not None,'No exact configured mower for this inspection.')
            serial,address=config
            record['packages']=reader.local_packages();record['local_packages_verified']=True
            asyncio.run(capture(record,raw_path,address,serial))
            record['finished_at']=reader.now()
            raw_path.write_text(json.dumps(record,indent=2),encoding='utf-8')
            inspections.complete(args.request,claim['token'],record,guard)
        except Exception as error:
            record.update(status='FIRMWARE_PREFLIGHT_STOPPED',finished_at=reader.now(),error=type(error).__name__+': '+str(error))
            # Keep a partial capture for diagnosis, never accept it as an image.
            if owns_raw:raw_path.write_text(json.dumps(record,indent=2),encoding='utf-8')
            inspections.fail(args.request,claim['token'],'read_failed',guard)
        result=inspections.get(args.request)
        print(json.dumps({'inspection_id':args.request,'status':result['status'],'capture_attempted':True}))
        return 0 if result['status']=='captured' else 1


if __name__=='__main__':raise SystemExit(main())
