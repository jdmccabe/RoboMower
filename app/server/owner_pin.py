"""Opt-in current-user encryption for a PIN bound to one exact mower."""
import base64
from hashlib import sha256
import json
from pathlib import Path
import re

from .credentials import CredentialError,dpapi
from .map_locations import VERSION,serial_number

PURPOSE='RoboMower native owner PIN'


def validate_pin(pin):
    if not isinstance(pin,str) or not re.fullmatch('[0-9]{4}',pin):
        raise ValueError('Enter the mower PIN as four digits.')
    return pin


def binding(snapshot):
    mower=snapshot.get('mower') or {};mid=mower.get('id');serial=serial_number(mower.get('serial_number'))
    if not isinstance(mid,str) or not 1<=len(mid)<=128 or serial is None:
        raise ValueError('A selected mower and verified serial are required for its saved PIN.')
    return {'mower_id':mid,'serial_number':serial,'main_version':VERSION}


class OwnerPinVault:
    def __init__(self,root,protect=dpapi):
        self.root=Path(root);self.protect=protect;self.errors={}

    def path(self,mid):return self.root/(sha256(mid.encode('utf-8')).hexdigest()+'.dpapi')

    def _header(self,expected):
        try:
            with self.path(expected['mower_id']).open('rb') as stream:raw=stream.read(32769)
        except FileNotFoundError:return None
        if len(raw)>32768:raise ValueError('Oversized saved PIN box.')
        box=json.loads(raw)
        if not isinstance(box,dict) or set(box)!={'version','scope','binding','protected_data'} or box['version']!=1 \
                or box['scope']!='windows-current-user' or box['binding']!=expected or not isinstance(box['protected_data'],str):
            raise ValueError('The saved PIN binding differs.')
        data=base64.b64decode(box['protected_data'],validate=True)
        if not data:raise ValueError('Empty saved PIN box.')
        return data

    def status(self,snapshot):
        try:
            expected=binding(snapshot);saved=self._header(expected) is not None
            error=self.errors.get(expected['mower_id'])
            return {'saved':saved and not error,'error':error}
        except (ValueError,TypeError,OSError):
            return {'saved':False,'error':'The saved mower PIN is unavailable. Enter it again or forget the saved PIN.'}

    def save(self,snapshot,pin):
        validate_pin(pin);expected=binding(snapshot)
        payload=json.dumps({'version':1,**expected,'pin':pin}).encode('utf-8')
        encrypted=self.protect(payload,purpose=PURPOSE)
        box={'version':1,'scope':'windows-current-user','binding':expected,
            'protected_data':base64.b64encode(encrypted).decode('ascii')}
        self.root.mkdir(parents=True,exist_ok=True)
        path=self.path(expected['mower_id']);pending=path.with_suffix('.tmp')
        pending.write_text(json.dumps(box),encoding='ascii');pending.replace(path)
        self.errors.pop(expected['mower_id'],None)

    def load(self,snapshot):
        mid=(snapshot.get('mower') or {}).get('id')
        try:
            expected=binding(snapshot);data=self._header(expected)
            if data is None:return None
            payload=json.loads(self.protect(data,decrypt=True,purpose=PURPOSE))
            if not isinstance(payload,dict) or set(payload)!={'version','mower_id','serial_number','main_version','pin'} \
                    or payload['version']!=1 or {key:payload[key] for key in expected}!=expected:
                raise ValueError('The encrypted mower PIN binding differs.')
            pin=validate_pin(payload['pin']);self.errors.pop(mid,None);return pin
        except (CredentialError,ValueError,TypeError,KeyError,OSError):
            message='The saved mower PIN could not be opened for this mower. Enter it again or forget it.'
            if isinstance(mid,str):self.errors[mid]=message
            raise CredentialError(message) from None

    def forget(self,snapshot):
        mid=(snapshot.get('mower') or {}).get('id')
        if not isinstance(mid,str) or not 1<=len(mid)<=128:raise ValueError('Select the mower whose saved PIN should be forgotten.')
        self.path(mid).unlink(missing_ok=True);self.errors.pop(mid,None)
