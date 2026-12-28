"""Fixed Main112.3 telemetry schema; no vendor metadata or private keys needed.

Unknown and missing readings are visible. Native ticks and boot/cycle counters
are preserved without assigning UTC time, terrain placement or cutting credit.
"""
from io import BytesIO
import struct
import zlib

import cbor2

from .collector_protocol import MAX_FILE, require


VERSION = '40.16_Main-App-P21NA_112.3'
MAX_EXPANDED = 1024 * 1024
MAX_SAMPLES = 1024
WHEEL_PROFILE = bytes.fromhex('a453cab3b47081d3600dd4f938530c6fd72cd880aa404b407b6bf7cc8fcfc597')
WHEEL_SCHEMA = {(4338,3):('speed','<h',('speed_mm_s',)), (4338,14):('rotation','<Bi',('index','counter_raw'))}
# Little-endian response fields, not a dump of the vendor's metadata database.
SCHEMA = {
    (5242, 5): ('position', '<iiihiih', ('x_mm','y_mm','z_mm','heading_tenths','accuracy_xy_mm','accuracy_z_mm','accuracy_heading_tenths')),
    (5242, 11): ('origin', '<ii', ('longitude_e7','latitude_e7')),
    (5242, 8): ('ready', '<B', ('value',)),
    (5242, 9): ('reliable', '<B', ('value',)),
    (5844, 1): ('trusted', '<B', ('value',)),
    (4958, 5): ('orientation', '<hhh', ('roll_tenths','pitch_tenths','yaw_tenths')),
    (4958, 2): ('slope', '<h', ('tenths',)),
    (4958, 4): ('sensor_ok', '<B', ('value',)),
    (5000, 26): ('motion', '<h', ('speed_mm_s',)),
    (5318, 7): ('blade', '<BH', ('motor','measured_rpm')),
    (5318, 12): ('blade_state', '<BB', ('motor','running_state')),
    (4586, 2): ('state', '<B', ('value',)),
    (4586, 3): ('activity', '<B', ('value',)),
    (4586, 6): ('error', '<I', ('value',)),
    (4804, 3): ('maintenance', '<IIII', ('application_restarts','counter_reset_time_raw','collector_cycle','flags')),
}


def uint(value):
    return type(value) is int and 0 <= value < 2**32


def tree(value, depth=0, budget=None):
    if budget is None:
        budget = [100000]
    budget[0] -= 1
    require(depth <= 20 and budget[0] >= 0, 'Collector CBOR exceeds structural limits.')
    if type(value) is dict:
        for key, item in value.items():
            require(type(key) in (str, int), 'Invalid collector map key.')
            tree(key, depth+1, budget)
            tree(item, depth+1, budget)
    elif type(value) is list:
        for item in value:
            tree(item, depth+1, budget)
    else:
        require(type(value) in (str, bytes, int, bool, type(None)), 'Unsupported collector CBOR value.')


def document(raw):
    require(type(raw) is bytes and 0 < len(raw) <= MAX_FILE, 'Invalid compressed collector size.')
    try:
        inflater = zlib.decompressobj(16 + zlib.MAX_WBITS)
        expanded = inflater.decompress(raw, MAX_EXPANDED + 1)
        require(len(expanded) <= MAX_EXPANDED and inflater.eof and not inflater.unused_data
                and not inflater.unconsumed_tail, 'Incomplete, oversized or concatenated collector gzip.')
        stream = BytesIO(expanded)
        decoded = cbor2.CBORDecoder(stream, max_depth=20, allow_duplicate_keys=False).decode()
        require(stream.tell() == len(expanded), 'Trailing collector CBOR data.')
        tree(decoded)
        return decoded
    except (zlib.error, cbor2.CBORDecodeError) as error:
        raise ValueError('Invalid collector gzip/CBOR.') from error


def recording_rows(raw, maximum=MAX_SAMPLES):
    """Validate the common native envelope before a profile interprets its own fields."""
    data = document(raw)
    require(type(data) is dict and set(data) == {'swPkgVersion','cfgPkgVersion','nodes','recordings'}, 'Unknown collector envelope.')
    nodes = data['nodes']
    require(type(nodes) is list and len(nodes) == 1 and type(nodes[0]) is dict, 'One collector Main node required.')
    node = nodes[0]
    require(set(node) == {'ni','name','type','swVersionString'} and uint(node['ni'])
            and type(node['type']) is int and (node['name'],node['type'],node['swVersionString']) == ('Main',40,VERSION),
            'Unsupported collector Main identity/version.')
    records = data['recordings']
    require(type(records) is list and 0 < len(records) <= maximum, 'Invalid collector recording count.')
    sequence_present = 'sc' in records[0] if type(records[0]) is dict else False
    for index, record in enumerate(records):
        fields = {'sc','st','ms','rsp'} if sequence_present else {'st','ms','rsp'}
        require(type(record) is dict and set(record) == fields and uint(record['st']) and uint(record['ms'])
                and (not sequence_present or uint(record['sc'])), 'Invalid collector source clocks.')
        responses = record['rsp']
        require(type(responses) is list and len(responses) <= 1, 'Invalid collector node responses.')
        if responses:
            response = responses[0]
            require(type(response) is dict and set(response) == {'ni','a'} and type(response['ni']) is int
                    and response['ni'] == node['ni'] and type(response['a']) is dict
                    and set(response['a']) <= {'s','fl'}, 'Invalid collector response envelope.')
    return records, sequence_present


def decode(raw, *, wheels=False):
    records, sequence_present = recording_rows(raw)
    samples, breaks, steps = [], [], []
    for index, record in enumerate(records):
        readings, problems, original = {}, [], {}
        if record['rsp']:
            response = record['rsp'][0]
            for section, group in response['a'].items():
                require(type(group) is dict and len(group) <= 32, 'Invalid collector response group.')
                for command, value in group.items():
                    require(uint(command), 'Invalid collector command ID.')
                    operation = (command >> 16, command & 65535)
                    # Filtered values retain the complete RPC response, including
                    # an echoed motor byte. The maintenance argument filter is an
                    # opaque native value, not an echoed motor selector.
                    entries = list(value.items()) if section == 'fl' and type(value) is dict else [(None, value)]
                    require(len(entries) <= 4, 'Too many collector selectors.')
                    for selector, payload in entries:
                        require(type(payload) is bytes and len(payload) <= 256, 'Invalid collector response width.')
                        label = f'{section}:{command}:{selector}'
                        original[label] = payload.hex()
                        if wheels and operation in WHEEL_SCHEMA:
                            if section!='fl' or not uint(selector) or selector not in (0,1):
                                problems.append('unexpected_wheel_selector:'+label)
                                continue
                            kind,fmt,names=WHEEL_SCHEMA[operation]
                            name='wheel_'+('right','left')[selector]+'_'+kind
                            if len(payload)!=struct.calcsize(fmt):
                                problems.append('response_width:'+name)
                                continue
                            fields=dict(zip(names,struct.unpack(fmt,payload)))
                            if fields.get('index',selector)!=selector:
                                problems.append('unexpected_wheel_index:'+name)
                                continue
                            readings[name]=fields
                            continue
                        if operation not in SCHEMA or (section == 'fl' and
                            (not uint(selector) or operation not in ((5318,7),(5318,12),(4804,3)) or
                             operation[0] == 5318 and selector != 0)):
                            problems.append('unexpected_response:' + label)
                            continue
                        name, fmt, names = SCHEMA[operation]
                        if name in readings:
                            problems.append('duplicate_response:' + name)
                            continue
                        if len(payload) != struct.calcsize(fmt):
                            problems.append('response_width:' + name)
                            continue
                        values = dict(zip(names, struct.unpack(fmt, payload)))
                        if name in ('ready','reliable','trusted','sensor_ok') and values['value'] not in (0,1):
                            problems.append('invalid_boolean:' + name)
                            continue
                        if name in ('blade','blade_state') and values['motor'] != 0:
                            problems.append('unexpected_motor:' + name)
                            continue
                        if name == 'maintenance' and values['flags'] & 0xFF0000FC:
                            problems.append('maintenance_flags')
                            continue
                        readings[name] = values
        problems.extend('missing_response:' + name for name, _, _ in SCHEMA.values() if name not in readings)
        if wheels:
            for side in ('left','right'):
                for kind in ('speed','rotation'):
                    name='wheel_'+side+'_'+kind
                    if name not in readings:problems.append('missing_response:'+name)
        maintenance = readings.get('maintenance')
        sample = dict(ms_raw=record['ms'], st_raw=record['st'], sc_raw=record.get('sc'),
                      boot_identity=[maintenance['application_restarts'], maintenance['counter_reset_time_raw']] if maintenance else None,
                      cycle=maintenance['collector_cycle'] if maintenance else None,
                      readings=readings, raw_responses=original, problems=problems, complete=not problems)
        for name in ('roll','pitch'):
            sample[name+'_deg'] = readings['orientation'][name+'_tenths']/10 if 'orientation' in readings else None
        sample['slope_deg'] = readings['slope']['tenths']/10 if 'slope' in readings else None
        if samples:
            previous = samples[-1]
            step = sample['ms_raw'] - previous['ms_raw']
            if step > 0:
                steps.append(step)
            if previous['boot_identity'] is None or sample['boot_identity'] is None:
                breaks.append(dict(record=index, kind='boot_identity_unavailable'))
            elif previous['boot_identity'] != sample['boot_identity']:
                breaks.append(dict(record=index, kind='boot_changed'))
            elif sample['cycle'] != previous['cycle'] + 1:
                breaks.append(dict(record=index, kind='collector_cycle_gap_or_repeat'))
            if step <= 0 or step > 7500:
                breaks.append(dict(record=index, kind='native_clock_gap_or_reset'))
            if sequence_present and sample['sc_raw'] != previous['sc_raw'] + 1:
                breaks.append(dict(record=index, kind='native_sequence_gap_or_repeat'))
        samples.append(sample)
    return dict(source='authenticated_native_wifi', main_version=VERSION, file_bytes=len(raw), samples=samples,
                native_sequence_counter_present=sequence_present, counter_or_clock_breaks=breaks,
                raw_ms_span=samples[-1]['ms_raw']-samples[0]['ms_raw'] if not any('clock' in b['kind'] for b in breaks) else None,
                maximum_raw_ms_step=max(steps, default=None), absolute_time_qualified=False,
                terrain_qualified=False, cutting_credit=False)
