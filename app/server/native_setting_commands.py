"""One fixed native edit, with durable request identity and explicit readback."""
from datetime import datetime,timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess

from .map_locations import ROOT,VERSION,LocationError,serial_number,timestamp as location_timestamp
from .native_settings import validate as validate_snapshot,contract as read_contract
from .public_reports import require
from .validation import fingerprint,integer
from .commands import request_id

KIND='SetNativeSpotSensitivity'
WRITE_SCHEMA_SHA256='d3e401cb8350b9ef982bb6cf6002e5fffccef689bbbdc16d4753b73602ed85c0'
MAX_BYTES=256*1024


class NativeChangeUncertain(Exception):
    pass


def timestamp(value):
    try:return location_timestamp(value)
    except LocationError as error:raise ValueError(str(error)) from error


def validate_params(params):
    require(isinstance(params,dict) and set(params)=={'expected_value','expected_enabled','value'},'Unsupported native edit parameters.')
    integer(params['expected_value'],0,4,'Reviewed spot sensitivity');integer(params['value'],0,4,'Spot sensitivity')
    require(type(params['expected_enabled']) is bool,'Review the boolean automatic-spot state.')
    return params


def spot_reading(sample,serial):
    if sample is None:return None,None
    _,values,times=validate_snapshot(sample,serial)
    return values['SpotCutting.GetAllSettings'],times.get('SpotCutting.GetAllSettings')


def observed_verification(sample,serial,desired,*,before_value=None,completed_at=None):
    spot,at=spot_reading(sample,serial)
    value=(spot or {}).get('sensitivity')
    known=spot is not None and spot.get('available') is True and type(value) is int and 0<=value<=4
    labels=read_contract()['SpotCutting.GetAllSettings']['enum_labels']['sensitivity']
    return {'matches':value==desired if known else None,'before_value':before_value,'after_value':value if known else None,
        'before_display':labels.get(str(before_value),'Unavailable'),'after_display':labels.get(str(value),'Unavailable') if known else 'Unavailable',
        'observed_at':at,'requires_read':not known,'completed_at':completed_at or datetime.now(timezone.utc).isoformat(),
        'report_sha256':fingerprint(sample) if sample is not None else None}


def decode_change(record,snapshot,nonce,params):
    validate_params(params);request_id(nonce)
    require(isinstance(record,dict) and record.get('status')=='NATIVE_SPOT_CHANGE_FINISHED'
        and record.get('schema_sha256')==WRITE_SCHEMA_SHA256 and record.get('request_id')==nonce,
        'The native edit result has an unexpected identity or contract.')
    require(validate_params(record.get('params'))==params,'The native edit parameters differ.')
    serial=serial_number(snapshot['mower'].get('serial_number'))
    require(serial is not None and type(record.get('write_attempted')) is bool,'The native result lacks submission evidence.')
    sent=record['write_attempted'];identity=record.get('identity') or {}
    verified=record.get('identity_verified') is True
    if verified:
        require(type(identity.get('serial_number')) is int and identity['serial_number']==serial and identity.get('version')==VERSION,
            'The native result belongs to another mower or firmware.')
    else:require(not sent,'A native edit lacks verified mower identity.')
    start,finish=timestamp(record.get('captured_at')),timestamp(record.get('finished_at'))
    require(0<=(finish-start).total_seconds()<=85,'The native edit result window is invalid.')
    before,after=record.get('before_snapshot'),record.get('after_snapshot')
    for sample in (before,after):
        if sample is not None:
            require(verified and sample.get('source_command_id')==nonce and sample.get('origin')=='explicit_sensitivity_edit',
                'A native snapshot belongs to another command.')
            validate_snapshot(sample,serial)
            require(start<=timestamp(sample['captured_at'])<=timestamp(sample['finished_at'])<=finish,'Invalid native snapshot window.')
    prior,_=spot_reading(before,serial)
    if sent:
        require(prior is not None and prior.get('available') is True and type(prior.get('sensitivity')) is int
            and prior['sensitivity']==params['expected_value'] and prior.get('enabled') is params['expected_enabled'],
            'The submitted native edit did not match its reviewed preflight.')
    code=record.get('setter_result')
    require(code is None or type(code) is int and 0<=code<=255,'Invalid native setter result code.')
    require(sent or code is None,'An unsubmitted edit included a setter acknowledgement.')
    sample=after if after is not None else before if not sent else None
    native=observed_verification(sample,serial,params['value'],before_value=(prior or {}).get('sensitivity'),completed_at=finish.isoformat())
    if not sent:
        status='not_sent'
        message='The mower already reports the requested sensitivity. No write was sent.' if native['matches'] is True else \
            'No change sent. The fresh mower/configuration check did not match the reviewed edit.'
    elif code is None:
        status='uncertain'
        message='The write acknowledgement is unavailable. The request was not retried.'
    elif code:
        status='rejected';message='The mower rejected the sensitivity request. It was not retried.'
    else:
        status='accepted';message='The mower acknowledged the sensitivity request.'
    if sent:
        message+=' Readback matches the requested stored value.' if native['matches'] is True else \
            ' Readback differs from the request.' if native['matches'] is False else ' Read nearby settings to check its current value.'
    return {'command':{'status':status,'message':message,'native_verification':native,
        'submitted_at':record.get('write_prepared_at') if sent else None,'native_setter_result':code,
        'native_transport':'bluetooth','completed_at':finish.isoformat()},'snapshot':sample}


def execute_spot_change(bridge,snapshot,nonce,params,*,require_dormant=False):
    request_id(nonce);validate_params(params)
    config=bridge.configuration(snapshot)
    script=bridge.root/'firmware-research/change_spot_sensitivity.py'
    if config is None or not script.is_file():raise LocationError('The nearby spot editor is not configured for this mower.')
    if not bridge.lock.acquire(blocking=False):raise LocationError('A nearby read or edit is already running.')
    try:
        serial,address=config
        directory=bridge.root/'app/private/native-settings/changes'
        expected=(directory/f'change-{nonce}.json').resolve()
        command=[str(bridge.python),str(script),'--execute','--address',address,'--serial',str(serial),'--request-id',nonce]
        if require_dormant:command.append('--require-dormant')
        result=subprocess.run(command,input=json.dumps(params),cwd=script.parent,capture_output=True,text=True,encoding='utf-8',timeout=80,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
        summary=json.loads(result.stdout.strip().splitlines()[-1]);path=Path(summary['output']).resolve()
        require(result.returncode==0 and summary.get('status')=='NATIVE_SPOT_CHANGE_FINISHED' and path==expected
            and path.is_relative_to(directory.resolve()) and path.stat().st_size<=MAX_BYTES,'Invalid native edit result path or status.')
        record=json.loads(path.read_text(encoding='utf-8'))
        require(record.get('reader_sha256')==sha256(script.read_bytes()).hexdigest()
            and record.get('require_dormant') is require_dormant,'The native edit worker differs from its result.')
        decode_change(record,snapshot,nonce,params)
        return record
    except (subprocess.SubprocessError,OSError,ValueError,LocationError,KeyError,IndexError):
        raise NativeChangeUncertain('The native edit outcome could not be verified. Read nearby settings before another edit; nothing was retried.') from None
    finally:bridge.lock.release()
