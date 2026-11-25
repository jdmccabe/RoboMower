"""Six exact native operator settings, secret-free history and explicit outcomes."""
from datetime import datetime,timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess

from .commands import request_id
from .map_locations import ROOT,VERSION,LocationError,serial_number
from .native_settings import validate as validate_snapshot,contract as read_contract
from .native_setting_commands import NativeChangeUncertain,timestamp
from .owner_pin import validate_pin
from .public_reports import require
from .validation import fingerprint

KIND='SetNativeOperatorSetting'
WRITE_SCHEMA_SHA256='a55418709fb235170f74c3681ed50fdc46fdab84681bd209b8c1d3d65001ea10'


def contract():
    raw=(ROOT/'firmware-research/native_operator_settings_schema.json').read_bytes()
    require(sha256(raw).hexdigest()==WRITE_SCHEMA_SHA256,'The native operator contract changed.')
    document=json.loads(raw);require(document['version']==VERSION,'Unsupported operator setting firmware.')
    return document['settings']


def validate_params(params):
    require(isinstance(params,dict) and set(params)=={'setting','expected_value','value'},'Unsupported operator-setting parameters.')
    settings=contract();require(isinstance(params['setting'],str) and params['setting'] in settings,'Choose a supported native setting.')
    field=settings[params['setting']]['method']['inputs'][0]
    for key in ('expected_value','value'):
        value=params[key]
        valid=type(value) is bool if field[1]=='bool' else type(value) is int and str(value) in field[4]
        require(valid,'Choose a declared boolean or enum value for this setting.')
    return params


def reading(sample,serial,setting):
    if sample is None:return None,None
    spec=contract()[setting];_,values,times=validate_snapshot(sample,serial)
    row=values[spec['getter']]
    if row is None or spec['availability_field'] and row.get(spec['availability_field']) is not True:return None,times.get(spec['getter'])
    return row.get(spec['field']),times.get(spec['getter'])


def display_value(setting,value):
    spec=contract()[setting]
    if value is None:return 'Unavailable'
    if spec['method']['inputs'][0][1]=='bool':return ('No','Yes')[int(value)] if setting=='mower_house' else ('Disabled','Enabled')[int(value)]
    return read_contract()[spec['getter']]['enum_labels'][spec['field']].get(str(value),f'Unknown code {value}')


def observed_verification(sample,serial,params,*,before_value=None,completed_at=None):
    validate_params(params);value,at=reading(sample,serial,params['setting'])
    known=False
    if value is not None:
        try:validate_params({**params,'value':value});known=True
        except ValueError:pass
    return {'setting':params['setting'],'matches':type(value) is type(params['value']) and value==params['value'] if known else None,
        'before_value':before_value,'after_value':value if known else None,
        'before_display':display_value(params['setting'],before_value),'after_display':display_value(params['setting'],value) if known else 'Unavailable',
        'observed_at':at,'requires_read':not known,'completed_at':completed_at or datetime.now(timezone.utc).isoformat(),
        'report_sha256':fingerprint(sample) if sample is not None else None}


def role(row,value):
    current=((row or {}).get('values') or {}).get('loginLevel') or {}
    return type((row or {}).get('result')) is int and row['result']==0 and type(current.get('value')) is int and current['value']==value


def decode_change(record,snapshot,nonce,params):
    request_id(nonce);validate_params(params)
    require(isinstance(record,dict) and record.get('status')=='NATIVE_OPERATOR_EDIT_FINISHED' and record.get('schema_sha256')==WRITE_SCHEMA_SHA256
        and record.get('request_id')==nonce and validate_params(record.get('params'))==params,'The native operator result identity differs.')
    serial=serial_number(snapshot['mower'].get('serial_number'));identity=record.get('identity') or {}
    require(serial is not None and all(type(record.get(key)) is bool for key in ('write_attempted','pin_submitted_once','logout_sent_once')),
        'The native result lacks submission evidence.')
    sent=record['write_attempted'];pin_sent=record['pin_submitted_once'];verified=record.get('identity_verified') is True
    if verified:
        require(type(identity.get('serial_number')) is int and identity['serial_number']==serial and identity.get('version')==VERSION,
            'The native result belongs to another mower or firmware.')
    else:require(not sent and not pin_sent,'An owner operation lacks verified mower identity.')
    start,finish=timestamp(record.get('captured_at')),timestamp(record.get('finished_at'))
    require(0<=(finish-start).total_seconds()<=110,'The native operator result window differs.')
    initial,before,after=(record.get(key) for key in ('initial_snapshot','before_snapshot','after_snapshot'))
    for sample in (initial,before,after):
        if sample is not None:
            require(verified and sample.get('source_command_id')==nonce and sample.get('origin')=='explicit_operator_setting_edit',
                'The native snapshot belongs to another request.')
            validate_snapshot(sample,serial)
            require(start<=timestamp(sample['captured_at'])<=timestamp(sample['finished_at'])<=finish,'Invalid operator snapshot window.')
    auth=record.get('auth') or {};login_result=auth.get('login_result')
    require(login_result is None or type(login_result) is int and 0<=login_result<=255,'Invalid owner login result.')
    require(pin_sent or login_result is None,'An unsubmitted login included an acknowledgement.')
    authenticated=pin_sent and login_result==0 and role(auth.get('level_authenticated'),1)
    logout_row=auth.get('logout') or {}
    logout=record['logout_sent_once'] and type(logout_row.get('result')) is int and logout_row['result']==0 and role(auth.get('level_after_logout'),0)
    prior,_=reading(before or initial,serial,params['setting'])
    if sent:
        require(authenticated and before is not None and type(prior) is type(params['expected_value']) and prior==params['expected_value'],
            'The submitted native edit lacks ordinary owner access or the reviewed preflight.')
        prepared=timestamp(record.get('write_prepared_at'));_,at=reading(before,serial,params['setting'])
        require(at is not None and timestamp(before['finished_at'])<=prepared<=finish and 0<=(prepared-timestamp(at)).total_seconds()<=5,
            'The native edit preflight was not fresh at submission.')
    code=record.get('setter_result')
    require(code is None or type(code) is int and 0<=code<=255,'Invalid native setter result.')
    require(sent or code is None,'An unsubmitted edit included a setter acknowledgement.')
    sample=after if after is not None else (before or initial) if not sent else None
    native=observed_verification(sample,serial,params,before_value=prior,completed_at=finish.isoformat())
    if not sent:
        status='not_sent'
        message='The requested value is already stored. No change was sent.' if native['matches'] is True else \
            'No setting change was sent. Read the current values and review the configuration.'
        if pin_sent and login_result not in (None,0):message='No setting change was sent. The owner PIN was rejected and was not retried.'
        elif pin_sent and not authenticated:message='No setting change was sent. Owner login was not verified; the PIN was not retried.'
    elif code is None:status='uncertain';message='The setting acknowledgement is unavailable. The request was not retried.'
    elif code:status='rejected';message='The mower rejected the setting request. It was not retried.'
    else:status='accepted';message='The mower acknowledged the setting request.'
    if sent:
        message+=' Readback matches the requested stored value.' if native['matches'] is True else \
            ' Readback differs from the request.' if native['matches'] is False else ' Read nearby settings to check the current value.'
    if pin_sent and not logout:message+=' Logout was not confirmed.'
    login_status='verified' if authenticated else 'rejected' if pin_sent and login_result not in (None,0) else 'uncertain' if pin_sent else 'not_attempted'
    return {'command':{'status':status,'message':message,'native_verification':native,'native_transport':'bluetooth',
        'owner_auth':{'status':login_status,'logout_verified':logout,'saved_pin':False},
        'submitted_at':record.get('write_prepared_at') if sent else None,'native_setter_result':code,'completed_at':finish.isoformat()},'snapshot':sample}


def execute_change(bridge,snapshot,nonce,params,pin,*,require_stopped=False):
    request_id(nonce);validate_params(params);validate_pin(pin)
    config=bridge.configuration(snapshot);script=bridge.root/'firmware-research/change_operator_setting.py'
    if config is None or not script.is_file():raise LocationError('The nearby operator setting editor is not configured for this mower.')
    if not bridge.lock.acquire(blocking=False):raise LocationError('A nearby read or edit is already running.')
    try:
        serial,address=config;directory=bridge.root/'app/private/native-settings/operator-changes';expected=(directory/f'change-{nonce}.json').resolve()
        command=[str(bridge.python),str(script),'--execute','--address',address,'--serial',str(serial),'--request-id',nonce]
        if require_stopped:command.append('--require-stopped')
        payload=json.dumps({'params':params,'pin':pin})
        result=subprocess.run(command,input=payload,cwd=script.parent,capture_output=True,text=True,encoding='utf-8',timeout=100,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
        payload=None;pin=None
        summary=json.loads(result.stdout.strip().splitlines()[-1]);path=Path(summary['output']).resolve()
        require(result.returncode==0 and summary.get('status')=='NATIVE_OPERATOR_EDIT_FINISHED' and path==expected
            and path.is_relative_to(directory.resolve()) and path.stat().st_size<=256*1024,'The native operator result path or status differs.')
        record=json.loads(path.read_text(encoding='utf-8'))
        require(record.get('reader_sha256')==sha256(script.read_bytes()).hexdigest()
            and record.get('session_sha256')==sha256((bridge.root/'firmware-research/owner_operator_session.py').read_bytes()).hexdigest()
            and record.get('require_stopped') is require_stopped,'The native operator worker changed.')
        decode_change(record,snapshot,nonce,params);return record
    except Exception:
        raise NativeChangeUncertain('The owner setting outcome could not be verified. Nothing was retried.') from None
    finally:pin=None;bridge.lock.release()
