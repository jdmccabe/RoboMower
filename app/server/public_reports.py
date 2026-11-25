"""Shared storage and execution for fixed public scalar reports."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import threading

from .map_locations import ROOT,VERSION,LocationError,NativeLocationBridge,decode_rows,serial_number,timestamp
from .validation import fingerprint


def require(condition,message):
    if not condition:raise ValueError(message)


def validate_public_capture(record,serial,declared,schema_hash,status,label):
    require(isinstance(record,dict) and record.get('status')==status and record.get('schema_sha256')==schema_hash
        and record.get('identity_verified') is True,f'The {label} capture did not complete with the expected schema.')
    identity=record.get('identity') or {}
    require(type(identity.get('serial_number')) is int and identity['serial_number']==serial
        and identity.get('version')==VERSION,f'The {label} report belongs to another mower or firmware.')
    try:
        start,finish=timestamp(record.get('captured_at')),timestamp(record.get('finished_at'))
        require(0<=(finish-start).total_seconds()<=55,f'Invalid {label} capture window.')
        queries=record.get('queries')
        require(isinstance(queries,list) and all(isinstance(row,dict) and isinstance(row.get('name'),str) for row in queries),
            f'Invalid {label} getter list.')
        values,times=decode_rows(queries,declared,finish.isoformat())
        previous=start
        for row in queries:
            require(row.get('key')==row['name'] and row.get('arguments_hex')=='',f'Unexpected {label} getter arguments.')
            began,at=timestamp(row.get('started_at')),timestamp(row.get('observed_at'))
            require(previous<=began<=at<=finish,f'A {label} reply is outside its capture window.')
            require(type(row['result']) is int and 0<=row['result']<=255,f'Invalid {label} result code.')
            require(row['result']==0 or row.get('values') is None,f'A failed {label} getter supplied values.')
            previous=at
    except LocationError as error:
        raise ValueError(str(error)) from error
    return values,times


class PublicReportCache:
    label='public'
    byte_limit=128*1024

    def __init__(self,root):
        self.root=Path(root)
        self.lock=threading.RLock()

    def path(self,mower_id):return self.root/(sha256(mower_id.encode()).hexdigest()+'.json')

    def _read(self,mower_id):
        try:
            with self.path(mower_id).open('rb') as stream:raw=stream.read(self.byte_limit+1)
        except FileNotFoundError:return None
        except OSError:raise ValueError(f'The saved {self.label} report could not be read.') from None
        require(len(raw)<=self.byte_limit,f'The saved {self.label} report exceeds its size limit.')
        document=json.loads(raw)
        require(isinstance(document,dict) and document.get('mower_id')==mower_id and document.get('schema_version')==1
            and isinstance(document.get('capture'),dict) and document.get('sha256')==fingerprint(document['capture']),
            f'The saved {self.label} checksum differs.')
        return document['capture']

    def accept(self,snapshot,record):
        serial=serial_number(snapshot['mower'].get('serial_number'))
        require(serial is not None,f'A verified account serial is required for a {self.label} read.')
        self.validate(record,serial)
        mid=snapshot['mower']['id']
        with self.lock:
            old=self._read(mid)
            if old and old['identity']['serial_number']==serial and timestamp(old['finished_at'])>timestamp(record['finished_at']):return
            document={'schema_version':1,'mower_id':mid,'capture':record,'sha256':fingerprint(record)}
            raw=json.dumps(document,indent=2)
            require(len(raw.encode('utf-8'))<=self.byte_limit,f'The {self.label} report exceeds its size limit.')
            self.root.mkdir(parents=True,exist_ok=True)
            path=self.path(mid);pending=path.with_suffix('.tmp')
            pending.write_text(raw,encoding='utf-8');pending.replace(path)


class FixedPublicReadBridge(NativeLocationBridge):
    reader_name=None
    capture_slug=None
    capture_status=None
    label='public'
    byte_limit=128*1024
    timeout_seconds=70

    def __init__(self,location_bridge,root=ROOT):
        super().__init__(root)
        self.lock=getattr(location_bridge,'lock',None) or threading.Lock()
        require(self.reader_name and self.capture_slug and self.capture_status,'A fixed reader specification is required.')
        self.script=self.root/'firmware-research'/self.reader_name
        self.capture_root=self.root/'app/private'/self.capture_slug/'captures'

    def capture(self,snapshot):
        config=self.configuration(snapshot)
        if config is None:raise LocationError(f'The public {self.label} reader is not configured for this mower.')
        if not self.lock.acquire(blocking=False):raise LocationError('A nearby read is already running.')
        try:
            serial,address=config
            result=subprocess.run([str(self.python),str(self.script),'--execute','--address',address,'--serial',str(serial)],
                cwd=self.script.parent,capture_output=True,text=True,encoding='utf-8',timeout=self.timeout_seconds,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
            summary=json.loads(result.stdout.strip().splitlines()[-1])
            require(result.returncode==0 and summary.get('status')==self.capture_status,f'The public {self.label} capture failed.')
            path=Path(summary['output']).resolve()
            require(path.is_relative_to(self.capture_root.resolve()) and path.suffix=='.json' and path.stat().st_size<=self.byte_limit,
                f'Invalid public {self.label} capture path.')
            return json.loads(path.read_text(encoding='utf-8'))
        except (subprocess.SubprocessError,OSError,ValueError,KeyError,IndexError):
            raise LocationError(f'The nearby {self.label} read did not complete. The previous report was retained.') from None
        finally:self.lock.release()
