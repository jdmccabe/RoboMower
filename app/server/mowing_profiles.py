"""Profile identities and reports from the official Automower Connect API."""
import re

from .service_imports import ApiError, identifier
from .validation import fingerprint

ACTIVATE_PROFILE='ActivateProfile'
CREATE_PROFILE='CreateProfile'
RENAME_PROFILE='RenameProfile'
DELETE_PROFILE='DeleteProfile'
PROFILE_EDITS={CREATE_PROFILE,RENAME_PROFILE,DELETE_PROFILE}
PROFILE_COMMANDS=PROFILE_EDITS|{ACTIVATE_PROFILE}
PROFILE_SCOPED_COMMANDS={'SetCalendar','SetArea','StartInWorkArea','SetStayOutZone'}


def profile_id(value):
    if type(value) is int:
        value=str(value)
    if (not isinstance(value,str) or not re.fullmatch(r'[1-9][0-9]{0,18}',value)
        or int(value)>2**63-1):
        raise ValueError('Choose a valid mower profile ID.')
    return value


def profile_entry(row):
    key=profile_id(row['id'])
    name=row.get('name')
    return {'profile_id':key,'name':name if isinstance(name,str) and name.strip() else f'Profile {key}',
            'active':row['active'] if type(row.get('active')) is bool else None}


def review_profiles(document):
    try:
        entries=[profile_entry(row) for row in document['profiles']]
        keys={entry['profile_id'] for entry in entries}
        if len(keys)!=len(entries):
            raise ValueError()
    except (KeyError,TypeError,AttributeError,ValueError) as error:
        raise ValueError('Husqvarna returned an invalid or duplicate profile identity.') from error
    entries.sort(key=lambda entry:int(entry['profile_id']))
    active=[entry['profile_id'] for entry in entries if entry['active'] is True]
    return {'profiles':entries,'current_profile_id':active[0] if len(active)==1 else None,
            'revision':fingerprint(entries)}


def validate_profile_command(kind,params):
    fields={'profile_id','expected_profile_revision'}
    if kind in (CREATE_PROFILE,RENAME_PROFILE):
        fields.add('name')
    revision=params.get('expected_profile_revision')
    if (set(params)!=fields or not isinstance(params.get('profile_id'),str) or
        not isinstance(revision,str) or not re.fullmatch(r'[0-9a-f]{64}',revision)):
        raise ValueError('Review the current profile list before changing a profile.')
    profile_id(params['profile_id'])
    if 'name' in fields:
        name=params['name']
        if (not isinstance(name,str) or not name or name!=name.strip() or
            any(ord(character)<32 or ord(character)==127 for character in name)):
            raise ValueError('Enter a profile name without line breaks or surrounding spaces.')
    return params


def profile_command_plan(kind,params,snapshot,detail):
    if snapshot.get('connected') is not True:
        raise ValueError('The mower must report a connection before changing profiles.')
    review=review_profiles(detail)
    if review['revision']!=params['expected_profile_revision']:
        raise ValueError('The mowing profiles changed. Refresh the list and review the change again.')
    current=review['current_profile_id']
    if current is None:
        raise ValueError('The current profile could not be identified.')
    key=params['profile_id']
    target=next((entry for entry in review['profiles'] if entry['profile_id']==key),None)
    if kind in (ACTIVATE_PROFILE,DELETE_PROFILE):
        if not target or target['active'] is not False:
            raise ValueError('Choose an existing inactive profile.')
    elif key!=current:
        raise ValueError('Choose the current profile to copy or rename.')
    path=f'/mowers/{identifier(snapshot["mower"]["id"])}/profiles'
    plan={'method':'POST','path':path,'body':None,'accepted_status':200}
    if kind==ACTIVATE_PROFILE:
        return {**plan,'path':f'{path}/{key}'}
    plan['profile_before']={'current_profile_id':current,'profile_ids':[entry['profile_id'] for entry in review['profiles']],
                            'target_name':target['name']}
    if kind==DELETE_PROFILE:
        return {**plan,'method':'DELETE','path':f'{path}/{key}'}
    name=params['name']
    data={'type':'profile','attributes':{'name':name}}
    if kind==RENAME_PROFILE:
        if name==target['name']:
            raise ValueError('Enter a different name for the current profile.')
        # The current-profile PATCH accepts an optional int32 ID. Path IDs use int64.
        if int(key)<=2**31-1:
            data['id']=int(key)
        plan.update(method='PATCH',path=path+'/current')
    return {**plan,'body':{'data':data}}


def response_profile_id(resource):
    try:
        return profile_id(resource['data']['id'])
    except (KeyError,TypeError,ValueError):
        return None


def conflicting_profile_response(kind,params,plan,key):
    if not key:
        return False
    if kind==RENAME_PROFILE:
        return key!=params['profile_id']
    return key in plan['profile_before']['profile_ids']


def profile_edit_verification(operation,review):
    kind,params=operation['kind'],operation['params']
    key=params['profile_id']
    before=operation.get('profile_before')
    unknown={'matches':None,'profile_id':None,'name':None}
    if not before or not review['current_profile_id']:
        return {**unknown,'message':'The current profile and the reviewed list are needed to check this result.'}
    entries={entry['profile_id']:entry for entry in review['profiles']}
    returned=operation.get('profile_response_id')
    if returned and conflicting_profile_response(kind,params,operation,returned):
        return {**unknown,'message':'The response named a different profile than expected. Review the latest list.'}
    if kind==CREATE_PROFILE:
        candidates=[entry for entry in entries.values() if entry['profile_id'] not in before['profile_ids']
                    and entry['active'] is False and entry['name']==params['name']
                    and (returned is None or entry['profile_id']==returned)]
        if len(candidates)>1:
            return {**unknown,'message':'Several new profiles match the requested name. The exact copy is unconfirmed.'}
        if candidates:
            return {'matches':True,'profile_id':candidates[0]['profile_id'],'name':params['name'],
                    'message':f'The profile list shows a new inactive copy named {params["name"]}.'}
        return {'matches':False,'profile_id':returned,'name':params['name'],
                'message':'The profile list has yet to show the requested inactive copy.'}
    if kind==RENAME_PROFILE:
        entry=entries.get(key)
        name=entry['name'] if entry else None
        matches=name==params['name']
        return {'matches':matches,'profile_id':key,'name':name,
                'message':f'The profile list shows the new name {name}.' if matches else
                          'The profile list has yet to show the requested name.'}
    name=before['target_name']
    missing=key not in entries
    return {'matches':missing,'profile_id':key,'name':name,
            'message':f'The profile list no longer includes {name}.' if missing else
                      f'The profile list still includes {name}.'}


def read_current_profile(client,mower_id):
    _,resource=client.request('GET',f'/mowers/{identifier(mower_id)}/profiles/current')
    try:
        data=resource.get('data')
        if data is None or data=={}:
            return None
        entry=profile_entry({**data['attributes'],'id':data['id']})
        if entry['active'] is False:
            raise ValueError()
        return entry
    except (KeyError,TypeError,AttributeError,ValueError) as error:
        raise ApiError('Husqvarna returned an invalid current profile report.') from error


def profile_context(activation):
    if not activation:
        return None
    return {'activation_id':activation['id'],
            'profile_id':(activation.get('profile_verification') or {}).get('profile_id')}


def scoped_fingerprint(data,revision):
    return fingerprint({'installation_revision':revision,'data':data} if revision else data)
