"""Saved public firmware reports with separately dated board and research records."""
from datetime import datetime,timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import threading

from .map_locations import FRESH_SECONDS,ROOT,VERSION,LocationError,NativeLocationBridge,serial_number,timestamp
from .validation import fingerprint

SCHEMA_SHA256='6a0ac1bf7d2ebb5637fb882c554a89a9b4064511eaaa19fca2beaa85b09192e7'
MAX_BYTES=512*1024
NODE_FIELDS=('name','node_type','board_type','serial_number','boot_version','application_version')
NODE_IDENTITY=('name','node_type','serial_number')
BASELINE=ROOT/'docs/verification/radio-probe-deadline-live-2026-11-09.json'


def require(condition,message):
    if not condition:
        raise ValueError(message)


def contract():
    raw=(ROOT/'firmware-research/firmware_inventory_schema.json').read_bytes()
    require(sha256(raw).hexdigest()==SCHEMA_SHA256,'The public firmware inventory schema changed.')
    document=json.loads(raw)
    require(document['version']==VERSION,'Unsupported inventory schema.')
    return {method['key']:method for method in document['methods']}


def text(value):
    return isinstance(value,str) and len(value)<=4096 and all(32<=ord(char)<=126 for char in value)


def decode_capture(record,serial):
    declared=contract()
    require(isinstance(record,dict) and record.get('status')=='PUBLIC_FIRMWARE_INVENTORY_CAPTURED'
            and record.get('identity_verified') is True,'The public inventory capture did not complete.')
    require(record.get('schema_sha256')==SCHEMA_SHA256,'The inventory schema differs.')
    identity=record.get('identity') or {}
    require(type(identity.get('serial_number')) is int and identity['serial_number']==serial
            and text(identity.get('version')) and identity['version'],'The inventory belongs to another mower.')
    try:
        start,finish=timestamp(record.get('captured_at')),timestamp(record.get('finished_at'))
        require(0<=(finish-start).total_seconds()<=100,'The inventory capture window is invalid.')
        identity_at=timestamp(record.get('identity_observed_at'))
        require(start<=identity_at<=finish,'The identity timestamp is outside the capture window.')
    except LocationError as error:
        raise ValueError(str(error)) from error

    def reply(key,row,index=None):
        require(isinstance(row,dict) and row.get('operation')==declared[key]['operation']
                and row.get('index')==index and (index is None or type(row.get('index')) is int),
                'Unexpected inventory operation or index.')
        result=row.get('result')
        require(type(result) is int and 0<=result<=255,'Invalid inventory result code.')
        try:
            require(start<=timestamp(row.get('observed_at'))<=finish,'An inventory reply falls outside its capture window.')
        except LocationError as error:
            raise ValueError(str(error)) from error
        value=row.get('value')
        if result:
            require(value is None,'A failed inventory getter supplied a value.')
            return None
        kind=declared[key]['output']
        if kind=='none':
            require(value is None,'Unexpected inventory refresh output.')
        elif kind=='uint32':
            require(type(value) is int and 0<=value<=0xffffffff,'Invalid inventory integer.')
        elif kind=='version':
            require(text(value) and re.fullmatch(r'[0-9]{1,3}\.[0-9]{1,3}',value)
                    and all(int(part)<=255 for part in value.split('.')),'Invalid board version.')
        else:
            require(text(value) and (kind!='ascii64' or len(value)<=64),'Invalid inventory text.')
        return value

    base={'main':{'version':identity['version'],'package':None,'read_at':identity_at.isoformat()},
          'inventory_status':'unsupported_version','inventory':None}
    if identity['version']!=VERSION:
        require(record.get('package') is None and record.get('inventory') is None,
                'An unsupported Main version included inventory queries.')
        return base
    base['main']['package']=reply('package',record.get('package'))
    inventory=record.get('inventory')
    require(isinstance(inventory,dict),'The inventory query sequence is missing.')
    count=reply('count',inventory.get('count_before'))
    refreshed=False
    if count==0:
        refresh=inventory.get('refresh')
        reply('refresh',refresh)
        refreshed=refresh['result']==0
        if refreshed:
            count=reply('count',inventory.get('count_after'))
        else:
            require(inventory.get('count_after') is None,'A failed refresh was followed by an unexpected count read.')
            count=None
    else:
        require(inventory.get('refresh') is None and inventory.get('count_after') is None,
                'A refresh requires an empty initial inventory.')
    nodes=inventory.get('nodes')
    require(isinstance(nodes,list),'Invalid inventory nodes.')
    settling=inventory.get('settle_counts')
    if settling is not None:
        require(count is not None and isinstance(settling,list) and 1<=len(settling)<=7,
                'Invalid inventory discovery observations.')
        consecutive=1 if count>0 else 0
        for observation in settling:
            require(consecutive<3 and count is not None,'Unexpected observations after discovery completed.')
            value=reply('count',observation)
            require(value is None or value<=32,'Unsupported discovery count.')
            consecutive=consecutive+1 if value is not None and value>0 and value==count else 1 if value is not None and value>0 else 0
            count=value
        stable=consecutive>=3
        require(inventory.get('discovery_stable') is stable,'Discovery stability disagrees with its observations.')
        if not stable:
            require((len(settling)==7 or count is None) and not nodes and inventory.get('count_final') is None,
                    'Incomplete discovery supplied board rows.')
            return {**base,'inventory_status':'discovering' if count is not None else 'unavailable'}
    if count is None or count==0:
        require(not nodes and inventory.get('count_final') is None,'Unexpected nodes after an empty inventory.')
        return {**base,'inventory_status':'empty' if count==0 else 'unavailable'}
    require(1<=count<=32 and len(nodes)==count,'The inventory count differs from its node list.')
    decoded=[]
    for index,node in enumerate(nodes):
        require(isinstance(node,dict) and type(node.get('index')) is int and node['index']==index,'Invalid node index.')
        fields=node.get('fields')
        after=node.get('identity_after')
        require(isinstance(fields,dict) and set(fields)==set(NODE_FIELDS)
                and isinstance(after,dict) and set(after)==set(NODE_IDENTITY),'Incomplete node fields.')
        values={key:reply(key,fields[key],index) for key in NODE_FIELDS}
        checked={key:reply(key,after[key],index) for key in NODE_IDENTITY}
        stable=all(values[key] is not None and values[key]==checked[key] for key in NODE_IDENTITY)
        decoded.append({'index':index,'stable':stable,
                        **(values if stable else dict.fromkeys(NODE_FIELDS))})
    final_count=reply('count',inventory.get('count_final'))
    if final_count!=count:
        return {**base,'inventory_status':'unavailable' if final_count is None else 'changed_during_read'}
    return {**base,'inventory_status':'ready','inventory':{
        'read_at':finish.isoformat(),'main_version':VERSION,'node_count':count,'refreshed':refreshed,'nodes':decoded}}


def research_baseline():
    try:
        raw=BASELINE.read_bytes()
        document=json.loads(raw)
        restore=document['installations']['restore']
        digest=restore['after_sha256']
        require(document['status']=='LIVE_ROM_DOWNLOAD_AND_MAIN_TX_CONFIRMED_SYNC_TIMEOUT_EXACT_RESTORE_VERIFIED'
                and restore['before_blocks']==128 and restore['after_blocks']==128 and restore['stage_retired'] is True
                and isinstance(digest,str) and re.fullmatch(r'[0-9a-f]{64}',digest),'The reference lacks complete restore evidence.')
        return {'verified_date':document['local_date'],'image_sha256':digest,'image_bytes':128*16384,
                'current_image_verified':False,'evidence_sha256':sha256(raw).hexdigest()}
    except (OSError,ValueError,KeyError,TypeError):
        return None


class FirmwareInventory:
    def __init__(self,root):
        self.root=Path(root)
        self.lock=threading.RLock()

    def path(self,mower_id):
        return self.root/(sha256(mower_id.encode()).hexdigest()+'.json')

    def _read(self,mower_id):
        try:
            with self.path(mower_id).open('rb') as stream:
                raw=stream.read(MAX_BYTES+1)
        except FileNotFoundError:
            return None
        except OSError:
            raise ValueError('The saved firmware inventory could not be read.') from None
        require(len(raw)<=MAX_BYTES,'The saved inventory exceeds its size limit.')
        try:
            document=json.loads(raw)
        except (UnicodeError,ValueError):
            raise ValueError('The saved firmware inventory is unreadable.') from None
        require(isinstance(document,dict) and document.get('schema_version')==1 and document.get('mower_id')==mower_id
                and isinstance(document.get('capture'),dict),'Invalid saved firmware inventory.')
        payload={key:document.get(key) for key in ('capture','previous_inventory')}
        require(document.get('sha256')==fingerprint(payload),'The inventory checksum differs.')
        return document

    def accept(self,snapshot,record):
        mower=snapshot['mower']
        serial=serial_number(mower.get('serial_number'))
        require(serial is not None,'A verified account serial is required.')
        parsed=decode_capture(record,serial)
        with self.lock:
            saved=self._read(mower['id'])
            previous=None
            if saved and saved['capture']['identity']['serial_number']==serial:
                if timestamp(saved['capture']['finished_at'])>timestamp(record['finished_at']):
                    return
                if parsed['inventory_status']!='ready':
                    old=decode_capture(saved['capture'],serial)
                    previous=saved['capture'] if old['inventory_status']=='ready' else saved.get('previous_inventory')
            payload={'capture':record,'previous_inventory':previous}
            document={'schema_version':1,'mower_id':mower['id'],**payload,'sha256':fingerprint(payload)}
            raw=json.dumps(document,ensure_ascii=False,indent=2)
            require(len(raw.encode('utf-8'))<=MAX_BYTES,'The inventory exceeds its size limit.')
            self.root.mkdir(parents=True,exist_ok=True)
            path=self.path(mower['id'])
            pending=path.with_suffix('.tmp')
            pending.write_text(raw,encoding='utf-8')
            pending.replace(path)

    def view(self,snapshot,now=None):
        mower=snapshot['mower']
        saved=self._read(mower['id'])
        serial=serial_number(mower.get('serial_number'))
        if not saved or serial is None or (saved['capture'].get('identity') or {}).get('serial_number')!=serial:
            return {'status':'needs_read','mower_id':mower['id'],'baseline':research_baseline()}
        record=saved['capture']
        parsed=decode_capture(record,serial)
        inventory=parsed['inventory']
        if inventory is not None:
            inventory={**inventory,'source':'current_capture'}
        elif saved.get('previous_inventory'):
            previous=decode_capture(saved['previous_inventory'],serial)
            require(previous['inventory_status']=='ready','The previous inventory is incomplete.')
            inventory={**previous['inventory'],'source':'previous_capture'}
        now=now or datetime.now(timezone.utc)
        age=(now-timestamp(parsed['main']['read_at'])).total_seconds()
        freshness='clock_mismatch' if (timestamp(record['finished_at'])-now).total_seconds()>5 else 'stale' if age>FRESH_SECONDS else 'recent'
        return {'status':'ready','mower_id':mower['id'],'main':parsed['main'],'inventory_status':parsed['inventory_status'],
                'inventory':inventory,'freshness':freshness,
                'fresh_for_ms':max(0,round((FRESH_SECONDS-age)*1000)) if freshness=='recent' else 0,
                'capture':{'started_at':record['captured_at'],'finished_at':record['finished_at'],
                           'sha256':fingerprint(record)},'baseline':research_baseline()}


class NativeInventoryBridge(NativeLocationBridge):
    def __init__(self,location_bridge,root=ROOT):
        super().__init__(root)
        self.lock=getattr(location_bridge,'lock',None) or threading.Lock()
        self.script=self.root/'firmware-research/capture_firmware_inventory.py'
        self.capture_root=self.root/'app/private/firmware-inventory/captures'

    def capture(self,snapshot):
        config=self.configuration(snapshot)
        if config is None:
            raise LocationError('The public inventory reader is not configured for this mower.')
        if not self.lock.acquire(blocking=False):
            raise LocationError('A nearby read is already running.')
        try:
            serial,address=config
            result=subprocess.run([str(self.python),str(self.script),'--execute','--address',address,'--serial',str(serial)],
                cwd=self.script.parent,capture_output=True,text=True,encoding='utf-8',timeout=110,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
            summary=json.loads(result.stdout.strip().splitlines()[-1])
            require(result.returncode==0 and summary.get('status')=='PUBLIC_FIRMWARE_INVENTORY_CAPTURED','The public inventory capture failed.')
            path=Path(summary['output']).resolve()
            require(path.is_relative_to(self.capture_root.resolve()) and path.suffix=='.json' and path.stat().st_size<=MAX_BYTES,
                    'The public inventory capture path is invalid.')
            return json.loads(path.read_text(encoding='utf-8'))
        except (subprocess.SubprocessError,OSError,ValueError,KeyError,IndexError):
            raise LocationError('The nearby inventory read did not complete. The previous report was retained.') from None
        finally:
            self.lock.release()
