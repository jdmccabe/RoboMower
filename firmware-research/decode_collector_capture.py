"""Offline decoding of verified native collector captures. Never opens a radio.

RPC command IDs are not attribute IDs. Responses absent from an individual
record remain absent; this tool never fills gaps or assigns cutting credit.
"""
import argparse
from collections import Counter,defaultdict
from io import BytesIO
import hashlib
import json
from pathlib import Path
import re
import struct
import zlib
import cbor2

ROOT=Path(__file__).resolve().parent
VERSION='40.16_Main-App-P21NA_112.3'
MODEL_SHA='02854e2f6a71734f86e19d0a6849434e6bc3e3fe7ef35f8717ed7166df9753b6'
PRIMITIVES={'bool':('B',1),'uint8':('B',1),'sint8':('b',1),'uint16':('H',2),'sint16':('h',2),
    'uint32':('I',4),'sint32':('i',4),'uint64':('Q',8),'sint64':('q',8)}
MAX_EXPANDED=4*1024*1024


def require(value,message):
    if not value:raise ValueError(message)


def sha(raw):return hashlib.sha256(raw).hexdigest()
def uint(value,bits=32):return type(value) is int and 0<=value<2**bits


def plain_tree(value,depth=0,budget=None):
    if budget is None:budget=[50000]
    budget[0]-=1
    require(depth<=32 and budget[0]>=0,'CBOR object exceeds inspection limits.')
    if isinstance(value,dict):
        for key,item in value.items():
            require(type(key) in (str,int,bytes),'Unsupported CBOR map key.')
            plain_tree(key,depth+1,budget);plain_tree(item,depth+1,budget)
    elif isinstance(value,list):
        for item in value:plain_tree(item,depth+1,budget)
    else:require(type(value) in (str,bytes,int,bool,type(None)),'Unsupported CBOR semantic value.')


def cbor_document(raw,maximum):
    require(isinstance(raw,bytes) and 0<len(raw)<=maximum,'Invalid CBOR input size.')
    stream=BytesIO(raw)
    value=cbor2.CBORDecoder(stream,max_depth=32,allow_duplicate_keys=False).decode()
    require(stream.tell()==len(raw),'Trailing CBOR bytes or another document.')
    plain_tree(value);return value


def gzip_document(raw):
    require(isinstance(raw,bytes) and 0<len(raw)<=32*1024,'Invalid compressed log size.')
    inflater=zlib.decompressobj(16+zlib.MAX_WBITS)
    expanded=inflater.decompress(raw,MAX_EXPANDED+1)
    require(len(expanded)<=MAX_EXPANDED and inflater.eof and not inflater.unused_data and not inflater.unconsumed_tail,
        'Incomplete, oversized, trailing or concatenated gzip stream.')
    return cbor_document(expanded,MAX_EXPANDED),expanded


def model():
    raw=(ROOT/'private/main-p21na-112-3-model.json').read_bytes()
    require(sha(raw)==MODEL_SHA,'Exact Main metadata required.')
    return json.loads(raw)['body']


def method_index(metadata):
    result=defaultdict(list)
    for item in metadata['methods']:
        protocol={p['key']:int(p['value']) for p in item['protocol']}
        result[(protocol['msgType'],protocol['subCmd'])].append(item)
    return result


def scalar(type_name,types):
    seen=set();unit='';enums={}
    while type_name in types:
        require(type_name not in seen,'Recursive scalar alias.')
        seen.add(type_name);row=types[type_name];unit=unit or row.get('postfix','')
        enums=enums or {int(e['value'],0):e['key'] for e in row.get('enums',[])}
        type_name=row['type']
    require(type_name in PRIMITIVES,'Unsupported scalar '+type_name)
    return type_name,PRIMITIVES[type_name],unit,enums


def response_fields(method,raw,types,index=None):
    specs=[(p['name'],*scalar(p['type'],types)) for p in method.get('outParams',[])]
    require(sum(spec[2][1] for spec in specs)==len(raw),'Response width differs from exact RPC schema.')
    values={};offset=0
    for name,kind,(fmt,width),unit,enums in specs:
        value=struct.unpack_from('<'+fmt,raw,offset)[0];offset+=width
        if kind=='bool':require(value in (0,1),'Invalid encoded boolean.');value=bool(value)
        values[name]={'raw':value,'unit':unit}
        if enums:values[name]['symbol']=enums.get(value)
    inputs=method.get('inParams',[])
    if index is not None:
        require(len(inputs)==1,'Indexed command payload layout is unqualified.')
        input_name=inputs[0]['name']
        if input_name in values:require(values[input_name]['raw']==index,'Echoed index differs from recorded selector.')
    return values


def command_config(raw,metadata,sensor_allowlist):
    document=cbor_document(raw,24*1024)
    require(isinstance(document,dict) and document.get('fileType')=='GenericDataCollector','Unsupported collector config type.')
    nodes=document.get('nodes');require(isinstance(nodes,list) and 1<=len(nodes)<=16,'Invalid config nodes.')
    indexed=method_index(metadata);commands=[]
    for node in nodes:
        require(isinstance(node,dict) and type(node.get('name')) is str and uint(node.get('type')) and type(node.get('tifDefinitionFile')) is str,'Invalid config node.')
        rows=node.get('commands');require(isinstance(rows,list) and len(rows)<=512,'Invalid config command count.')
        for row in rows:
            require(isinstance(row,dict) and set(row)=={'desc','msgType','subCmd','payload','expectedRsp'},'Unknown config command structure.')
            require(all(type(row[k]) is str for k in row),'Invalid config command field.')
            major=int(row['msgType']);minor=int(row['subCmd'])
            require(uint(major,16) and uint(minor,16),'Invalid config command ID.')
            require(re.fullmatch(r'(?:[0-9a-fA-F]{2}){0,4096}',row['payload']) is not None
                and re.fullmatch(r'(?:[0-9a-fA-F]{2}){0,4096}',row['expectedRsp']) is not None,'Invalid command hex.')
            args=bytes.fromhex(row['payload']);template=bytes.fromhex(row['expectedRsp'])
            matches=indexed.get((major,minor),[]) if node['name']=='Main' and node['tifDefinitionFile']==VERSION else []
            name=matches[0]['family']+'.'+matches[0]['command'] if len(matches)==1 else None
            commands.append({'node':node['name'],'node_version':node['tifDefinitionFile'],'operation':[major,minor],
                'description':row['desc'],'method':name,'arguments_hex':args.hex(),'response_template_bytes':len(template),
                'response_template_all_zero':not any(template),'in_audited_sensor_allowlist':(major,minor,args) in sensor_allowlist and node['name']=='Main' and node['tifDefinitionFile']==VERSION,
                'known_side_effect':'removes obstacle queue entry' if name=='Obstacle.StackPop' else None})
    return {'file_type':document['fileType'],'header':{k:v for k,v in document.items() if k!='nodes'},'commands':commands,
        'note':'Config copied only. No listed command is executed. expectedRsp semantics are not inferred from its name.'}


def log_records(raw,metadata):
    document,expanded=gzip_document(raw)
    require(isinstance(document,dict) and set(document)=={'swPkgVersion','cfgPkgVersion','nodes','recordings'},'Unknown log envelope.')
    nodes=document['nodes'];require(isinstance(nodes,list) and len(nodes)<=16,'Invalid logged nodes.')
    by_node={}
    for node in nodes:
        require(isinstance(node,dict) and set(node)=={'ni','name','type','swVersionString'} and uint(node['ni'])
            and uint(node['type']) and type(node['name']) is str and type(node['swVersionString']) is str,'Invalid log node identity.')
        require(node['ni'] not in by_node,'Duplicate logged node ID.');by_node[node['ni']]=node
    records=document['recordings'];require(isinstance(records,list) and len(records)<=4096,'Too many recordings.')
    methods=method_index(metadata);types={t['name']:t for t in metadata['types']};output=[];previous=None;steps=[];breaks=[]
    sequence_present=None
    for number,record in enumerate(records):
        require(isinstance(record,dict) and set(record) in ({'sc','st','ms','rsp'},{'st','ms','rsp'})
                and all(uint(record[k]) for k in ('st','ms')) and ('sc' not in record or uint(record['sc'])),
                'Invalid record clock/counter fields.')
        if sequence_present is None:
            sequence_present='sc' in record
        require(('sc' in record)==sequence_present,'Mixed sequence-counter formats within one collector file.')
        if previous:
            if sequence_present and record['sc']!=previous['sc']+1:breaks.append({'record':number,'kind':'sequence_gap_or_reset'})
            if record['ms']<previous['ms']:breaks.append({'record':number,'kind':'millisecond_clock_reset_or_wrap'})
            else:steps.append(record['ms']-previous['ms'])
        previous=record;responses=record['rsp'];require(isinstance(responses,list) and len(responses)<=16,'Invalid node responses.')
        values=[];seen_nodes=set()
        for response in responses:
            require(isinstance(response,dict) and set(response)=={'ni','a'} and uint(response['ni']) and response['ni'] in by_node and response['ni'] not in seen_nodes,'Invalid or repeated response node.')
            seen_nodes.add(response['ni']);node=by_node[response['ni']]
            groups=response['a'];require(isinstance(groups,dict) and len(groups)<=8,'Invalid response groups.')
            for section,group in groups.items():
                require(type(section) is str and isinstance(group,dict),'Invalid response section.')
                for key,value in group.items():
                    require(uint(key),'Invalid composite command ID.')
                    entries=[(None,value)] if section=='s' else list(value.items()) if isinstance(value,dict) else [(None,value)]
                    for selector,data in entries:
                        require(isinstance(data,bytes) and len(data)<=65536,'Invalid raw command response.')
                        op=(key>>16,key&0xffff)
                        item={'node':node['name'],'node_index':node['ni'],'node_version':node['swVersionString'],'section':section,
                            'operation':list(op),'selector':selector if type(selector) in (int,str,type(None)) else {'bytes_hex':selector.hex()},'raw_hex':data.hex()}
                        matches=methods.get(op,[]) if node['name']=='Main' and node['swVersionString']==VERSION else []
                        if len(matches)==1:
                            method=matches[0];item['method']=method['family']+'.'+method['command']
                            try:
                                require(section=='s' or section=='fl' and uint(selector),'Unqualified response section/selector encoding.')
                                item['fields']=response_fields(method,data,types,selector)
                            except ValueError as error:item['decode_limit']=str(error)
                        else:item['decode_limit']='Exact node schema unavailable or command is ambiguous.'
                        values.append(item)
        output.append({'record_index':number,'sc_raw':record.get('sc'),'st_raw':record['st'],'ms_raw':record['ms'],'responses':values})
    counts=Counter(v.get('method','unresolved') for r in output for v in r['responses'] if v['node']=='Main')
    seen={tuple(v['operation']) for r in output for v in r['responses'] if v['node']=='Main'}
    return {'software_package':document['swPkgVersion'],'configuration_package':document['cfgPkgVersion'],'nodes':nodes,
        'recordings':output,'summary':{'records':len(output),'expanded_bytes':len(expanded),'main_command_counts':dict(counts),
            'native_sequence_counter_present':sequence_present,'counter_or_clock_breaks':breaks,'maximum_raw_ms_step':max(steps,default=None),
            'raw_ms_span':records[-1]['ms']-records[0]['ms'] if records and not any(b['kind']=='millisecond_clock_reset_or_wrap' for b in breaks) else None,
            'blade_measured_speed_present':(5318,7) in seen,'wheel_rotation_counter_present':(4338,14) in seen,
            'origin_present':(5242,11) in seen,'terrain_qualified':False,'cutting_credit':False},
        'limits':['Source st/ms/sc fields are retained raw; absolute clock/timezone calibration remains unqualified.',
            'Absent commands stay absent; no forward fill, interpolation, atomic sensor snapshot or cross-file boot identity is assumed.',
            'Composite IDs identify RPC commands. Attribute metadata IDs must not be substituted.',
            'Foreign node schemas remain opaque; this Main metadata cannot decode RTK/BMS/MotorControl versions.']}


def inspect_capture(directory,expected_serial,metadata):
    directory=directory.resolve();private=(ROOT/'private/onboard-logging-20261103').resolve()
    require(directory.is_relative_to(private),'Use the private collector capture directory.')
    capture_path=directory/'result.json';require(capture_path.stat().st_size<=2*1024*1024,'Capture report is too large.')
    capture=json.loads(capture_path.read_text())
    require(capture.get('identity_verified') is True and capture.get('metadata_sha256')==MODEL_SHA,'Capture did not verify mower identity/metadata.')
    require(capture.get('status') in ('NATIVE_COLLECTOR_FILES_COPIED','NATIVE_COLLECTOR_READ_STOPPED_NO_RETRY'),'Unsupported capture result.')
    identity={q['name']:q for q in capture['transport']['queries']}
    require(identity['node_version']['result']==identity['serial']['result']==0 and identity['node_version']['text']==VERSION
        and identity['serial']['value']==expected_serial,'Capture belongs to a different mower or version.')
    schema_raw=(ROOT/'native_telemetry_schema.json').read_bytes()
    require(sha(schema_raw)=='ec94f821f22655486646fea398dafb1627bc122f1624316e3c1be5479fc6d175','Sensor getter allowlist changed.')
    schema=json.loads(schema_raw);allowed={(r['operation'][0],r['operation'][1],bytes.fromhex(r['arguments_hex'])) for r in schema['context']+schema['sample']}
    downloads=capture['downloads'];require(isinstance(downloads,list) and 1<=len(downloads)<=3,'Invalid completed-file inventory.')
    configs={'Configs/'+name+'_emb.jbor' for name in ('LonaTimerData','MowerCyclePositionData','MowerCycleSlowPositionData','MowerCyclePeriodicData','MowerCycleMowerStateData')}
    files=[]
    for download in downloads:
        require(download['mower_path'] in configs or re.fullmatch(r'GenericDataCollector/Channel4/multiChannel_[0-9]{1,10}\.cbor\.gzip',download['mower_path']) is not None,'Unexpected copied source path.')
        path=Path(download['local_path']).resolve();require(path.is_relative_to(directory),'Capture file escaped its directory.')
        require(path.stat().st_size==download['bytes'] and 0<download['bytes']<=32*1024,'Invalid copied file size.')
        raw=path.read_bytes();require(sha(raw)==download['sha256'],'Copied file hash changed.')
        if path.suffix=='.jbor':decoded=command_config(raw,metadata,allowed)
        elif path.name.endswith('.cbor.gzip'):decoded=log_records(raw,metadata)
        else:raise ValueError('Unsupported copied collector file.')
        files.append({'mower_path':download['mower_path'],'bytes':len(raw),'sha256':sha(raw),'decoded':decoded})
    return {'status':'NATIVE_COLLECTOR_LOCAL_FILES_DECODED','source_capture_status':capture['status'],'capture_report_sha256':sha(capture_path.read_bytes()),'metadata_sha256':MODEL_SHA,
        'decoder_sha256':sha(Path(__file__).read_bytes()),'files':files,'hardware_requests':0}


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--capture',type=Path,required=True);parser.add_argument('--serial',type=int,required=True)
    args=parser.parse_args();require(uint(args.serial) and args.serial>0,'Expected owner serial required.')
    result=inspect_capture(args.capture,args.serial,model());destination=args.capture/('decoded-inspection-'+result['decoder_sha256'][:12]+'.json')
    with destination.open('x',encoding='utf-8') as output:json.dump(result,output,indent=2);output.write('\n')
    print(json.dumps({'status':result['status'],'files':[{'path':f['mower_path'],'summary':f['decoded']['summary'] if 'summary' in f['decoded'] else {'commands':len(f['decoded']['commands'])}} for f in result['files']],'output':str(destination)}))


if __name__=='__main__':main()
