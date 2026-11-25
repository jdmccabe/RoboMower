"""Fixed, read-only cloud detail routes and strict response envelopes."""
from .service_imports import identifier
from .validation import integer, fingerprint
from .calendar_data import normalize_tasks

# Reuse the one public client/error type without importing the service.
from automower import ApiError

KINDS={'messages','profiles','zones','work-area','calendar'}


def validate_detail(kind, key):
    if kind not in KINDS: raise ValueError('Unsupported mower detail.')
    if kind == 'work-area' or kind=='calendar' and key is not None: integer(key,0,2147483647,'Work area ID')
    elif kind=='calendar': pass
    elif key is not None: raise ValueError('This detail does not take an area ID.')


def decode_detail(kind, resource, key=None):
    try:
        data=resource['data']
        if kind == 'profiles':
            if not isinstance(data,list) or len(data)>100: raise ValueError()
            return {'profiles':[{**p['attributes'],'id':p['id']} for p in data]}
        attrs=data['attributes']
        if not isinstance(attrs,dict): raise ValueError()
        if kind=='zones' and not attrs:
            return {'available':False,'dirty':None,'zones':None}
        if kind=='calendar':
            if key is not None and attrs.get('workAreaId',data.get('id')) != key: raise ValueError()
            tasks=normalize_tasks(attrs['calendar']['tasks'],key)
            return {'tasks':tasks,'area_id':key,'clock':'mower_local'}
        if kind in ('messages','zones'):
            field='messages' if kind=='messages' else 'zones'
            if not isinstance(attrs.get(field),list) or len(attrs[field])>10000: raise ValueError()
            if any(not isinstance(row,dict) for row in attrs[field]): raise ValueError()
            return attrs
        if kind=='work-area':
            area_id=attrs.get('workAreaId',data.get('id'))
            if type(area_id) is not int or area_id != key: raise ValueError()
            return {**attrs,'workAreaId':area_id}
        raise ValueError()
    except (KeyError,TypeError,ValueError,AttributeError):
        raise ApiError('The cloud returned an unsupported detail response. The saved data was retained.') from None


def read_detail(client, mower_id, kind, key=None):
    validate_detail(kind,key)
    if kind=='calendar' and key is None:
        resource=client.mower(mower_id)
        if (resource.get('data') or {}).get('id')!=mower_id: raise ApiError('Wrong mower returned for schedule.')
        return decode_detail(kind,resource,key)
    if kind=='calendar':
        _,resource=client.request('GET','/mowers/'+identifier(mower_id)+f'/workAreas/{key}')
        return decode_detail(kind,resource,key)
    suffix={'messages':'messages','profiles':'profiles','zones':'stayOutZones','work-area':f'workAreas/{key}'}[kind]
    _,resource=client.request('GET','/mowers/'+identifier(mower_id)+'/'+suffix)
    return decode_detail(kind,resource,key)
