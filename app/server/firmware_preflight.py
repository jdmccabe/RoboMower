"""Compatibility evidence for the fixed signed diagnostic/restore pair; no installer."""
from datetime import datetime,timezone
from hashlib import sha256
import json
from os.path import commonprefix
import re

from .map_locations import ROOT,VERSION,FRESH_SECONDS,LocationError,serial_number,timestamp
from .public_reports import PublicReportCache,FixedPublicReadBridge,validate_public_capture,require
from .validation import fingerprint

SCHEMA_SHA256='267f7981f2ee9eb56e514210b4cd5a914cdd69cbc87dd6d8fdc4e8ac64aa4ed4'


def contract():
    raw=(ROOT/'firmware-research/firmware_preflight_schema.json').read_bytes()
    require(sha256(raw).hexdigest()==SCHEMA_SHA256,'The fixed firmware preflight schema changed.')
    declared=json.loads(raw)
    require(declared['version']==VERSION,'Unsupported preflight schema.')
    return declared


def gate_passed(spec,value):
    gate=spec['gate']
    if value is None:return False
    return value==gate['equals'] if 'equals' in gate else gate['minimum']<=value<=gate['maximum']


def display_value(spec,value):
    if value is None:return 'Unavailable'
    if type(value) is bool:return 'Yes' if value else 'No'
    field=spec['gate']['field'];labels=spec['enum_labels'].get(field,{})
    if labels:
        label=labels.get(str(value))
        if label is None:return f'Unknown code {value}'
        members=list(spec['outputs'][0][4].values())
        if label in members:
            prefix=commonprefix(members);prefix=prefix[:prefix.rfind('_')+1]
            label=label.removeprefix(prefix).replace('_',' ').capitalize()
        return label
    units=spec['outputs'][0][3]
    return f'{value}{" "+units if units else ""}'


def validate(record,serial):
    declared=contract();methods={row['name']:row for row in declared['methods']}
    require(isinstance(record,dict) and record.get('status')=='FIRMWARE_PREFLIGHT_CAPTURED'
        and record.get('schema_sha256')==SCHEMA_SHA256 and record.get('identity_verified') is True,
        'The fixed firmware preflight did not complete.')
    identity=record.get('identity') or {}
    require(isinstance(identity,dict) and type(identity.get('serial_number')) is int and identity['serial_number']==serial and identity.get('version')==VERSION,
        'The preflight belongs to another mower or Main version.')
    require(record.get('reader_sha256')==sha256((ROOT/'firmware-research/capture_firmware_preflight.py').read_bytes()).hexdigest(),
        'The preflight reader differs from the installed source.')
    require(record.get('local_packages_verified') is True and record.get('packages')==declared['packages'],
        'The matched signed diagnostic and restore files were not verified.')
    try:
        start,finish=timestamp(record.get('captured_at')),timestamp(record.get('finished_at'))
        require(0<=(finish-start).total_seconds()<=115,'Invalid preflight capture window.')
        identity_at=timestamp(record.get('identity_observed_at'))
        require(start<=identity_at<=finish,'Invalid preflight identity time.')
        def state(name,after_time):
            sample=record.get(name);require(isinstance(sample,dict),'The preflight state snapshot is missing.')
            began,ended=timestamp(sample.get('captured_at')),timestamp(sample.get('finished_at'))
            require(after_time<=began<=ended<=finish,'A preflight state snapshot is outside the capture window.')
            require(isinstance(sample.get('queries'),list) and all(isinstance(row,dict) for row in sample['queries'])
                and [row.get('name') for row in sample['queries']]==list(methods),
                'The fixed preflight status order differs.')
            public={**record,**sample,'status':'FIRMWARE_PREFLIGHT_STATE'}
            values,times=validate_public_capture(public,serial,methods,SCHEMA_SHA256,'FIRMWARE_PREFLIGHT_STATE','preflight state')
            result={spec['gate']['id']:(values[spec['name']] or {}).get(spec['gate']['field']) for spec in methods.values()}
            return result,began,ended,times
        before,_,cursor,times=state('before',identity_at)
        eligible=all(gate_passed(spec,before[spec['gate']['id']]) for spec in methods.values())
        blocks,alive=record.get('blocks'),record.get('keep_alive')
        require(isinstance(blocks,list) and isinstance(alive,list),'Invalid preflight fingerprint list.')
        if not eligible:
            require(not blocks and not alive and record.get('after') is None and record.get('identity_after') is None,
                'A blocked preflight unexpectedly read firmware fingerprints.')
            return declared,before,None,None,times
        require(len(blocks)==128 and len(alive)==8,'Complete image and keep-alive evidence is required.')
        for index,row in enumerate(blocks):
            if index%16==0:
                keep=alive[index//16]
                require(isinstance(keep,dict) and type(keep.get('before_block')) is int and keep['before_block']==index
                    and type(keep.get('result')) is int and keep['result']==0,'Unexpected keep-alive evidence.')
                began,ended=timestamp(keep.get('started_at')),timestamp(keep.get('observed_at'))
                require(cursor<=began<=ended<=finish,'Keep-alive time is outside the fingerprint sequence.');cursor=ended
            require(isinstance(row,dict) and type(row.get('offset')) is int and row['offset']==index*0x4000
                and isinstance(row.get('sha256'),str) and re.fullmatch('[0-9a-f]{64}',row['sha256']),
                'Invalid or duplicate firmware fingerprint.')
            began,ended=timestamp(row.get('started_at')),timestamp(row.get('observed_at'))
            require(cursor<=began<=ended<=finish,'A firmware fingerprint is outside its capture window.');cursor=ended
        final=record.get('identity_after') or {}
        require(isinstance(final,dict) and type(final.get('serial_number')) is int and final['serial_number']==serial and final.get('version')==VERSION,
            'Final preflight identity differs.')
        at=timestamp(final.get('observed_at'));require(cursor<=at<=finish,'Invalid final preflight identity time.')
        after,_,_,_=state('after',at)
        matched=next((name for name,image in declared['images'].items() if all(
            row['offset']==expected['offset'] and row['sha256']==expected['sha256'] for row,expected in zip(blocks,image['blocks']))),None)
        return declared,before,after,matched,times
    except LocationError as error:raise ValueError(str(error)) from error


class FirmwarePreflightCache(PublicReportCache):
    label='firmware preflight'
    byte_limit=512*1024
    validate=staticmethod(validate)

    def view(self,snapshot,now=None):
        mower=snapshot['mower'];record=self._read(mower['id']);serial=serial_number(mower.get('serial_number'))
        if record is None or serial is None or (record.get('identity') or {}).get('serial_number')!=serial:
            return {'status':'needs_read','mower_id':mower['id']}
        declared,before,after,matched,times=validate(record,serial);gates=[]
        for spec in declared['methods']:
            gate=spec['gate'];key=gate['id'];value=(after if after is not None else before)[key]
            passed=gate_passed(spec,before[key]) and (after is None or gate_passed(spec,after[key]))
            expected=display_value(spec,gate['equals']) if 'equals' in gate else f"{gate['minimum']}–{gate['maximum']} %"
            gates.append({'id':key,'label':gate['label'],'expected':expected,'before_value':before[key],
                'before_display':display_value(spec,before[key]),'value':value,'display':display_value(spec,value),
                'rechecked':after is not None,'passed':passed})
        compatibility='blocked' if after is None else 'state_changed' if not all(row['passed'] for row in gates) else 'matched' if matched else 'image_unrecognized'
        image=declared['images'].get(matched) if matched else None
        now=now or datetime.now(timezone.utc);oldest=min(times.values(),key=timestamp);age=(now-timestamp(oldest)).total_seconds()
        freshness='clock_mismatch' if (timestamp(record['finished_at'])-now).total_seconds()>5 else 'stale' if age>FRESH_SECONDS else 'recent'
        return {'status':'ready','mower_id':mower['id'],'main_version':VERSION,'compatibility':compatibility,'gates':gates,
            'minimum_battery_percent':25,'installation_available':False,'board_compatibility_verified':False,'freshness':freshness,
            'fresh_for_ms':max(0,round((FRESH_SECONDS-age)*1000)) if freshness=='recent' else 0,
            'packages':[{'mode':mode,**spec} for mode,spec in declared['packages'].items()],
            'image':{'status':'matched' if image else 'unrecognized' if after is not None else 'not_checked','matched':matched,
                'sha256':image['sha256'] if image else None,'blocks_checked':len(record['blocks']),'image_bytes':declared['image_bytes']},
            'capture':{'started_at':record['captured_at'],'finished_at':record['finished_at'],'sha256':fingerprint(record)}}


class NativeFirmwarePreflightBridge(FixedPublicReadBridge):
    reader_name='capture_firmware_preflight.py'
    capture_slug='firmware-preflight'
    capture_status='FIRMWARE_PREFLIGHT_CAPTURED'
    label='firmware preflight'
    byte_limit=512*1024
    timeout_seconds=120
