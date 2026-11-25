"""Read-only PIN/theft settings snapshot, offline by default.

No PIN value, login, settings write, keep-awake, reset, firmware or motion action.
A Bluetooth connection may wake Main. Wait until hardware reassembly is finished.
"""
import argparse
import asyncio
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import struct
from bleak import BleakClient, BleakScanner
from ble_status import Session, READ, frame
from ble_tls_trust_test import ADDRESS
import startup_no_pico as startup

ROOT=Path(__file__).resolve().parent
MODEL=ROOT/'private/main-p21na-112-3-model.json'
QUERIES=(('node_version',96,0),('serial',4698,10),('battery',4106,20),
         ('mower_state',4586,2),('mower_error',4586,6),
         ('local_operator',4664,12),('blocked',4664,1),
         ('stop_pin_required',4736,1),('stop_alarm',4736,7),
         ('motion_alarm',4736,13),('geofence',4734,2),
         ('startup_sequence_required',4698,2))


def definitions():
    content=MODEL.read_bytes();model=json.loads(content)['body']
    for name,major,minor in QUERIES:
        methods=[m for m in model['methods'] if
                 {p['key']:p['value'] for p in m.get('protocol',[])}.get('msgType')==str(major)
                 and {p['key']:p['value'] for p in m.get('protocol',[])}.get('subCmd')==str(minor)]
        if len(methods)!=1 or methods[0].get('inParams'):
            raise ValueError('Fixed getter definition differs: '+name)
        if 'IAUTHENTICAITON_LEVEL_NONE' not in methods[0].get('loginLevels',[]):
            raise ValueError('Getter is not public: '+name)
    return hashlib.sha256(content).hexdigest()


async def capture(run,record):
    def persist(): (run/'result.json').write_text(json.dumps(record,indent=2)+'\n')
    device=await BleakScanner.find_device_by_address(ADDRESS,timeout=8)
    if device is None: raise RuntimeError('Mower unavailable; no automatic retry')
    async with BleakClient(device,timeout=12,pair=False,
                           winrt={'use_cached_services':False,'address_type':'public'}) as client:
        session=Session(client);await client.start_notify(READ,session.receive)
        try:
            await asyncio.sleep(5)
            await session.read_status('Main',40,queries=QUERIES[:2])
            identity=session.report['queries']
            if (len(identity)!=2 or any(x['result']!=0 for x in identity)
                    or identity[0].get('text')!=startup.VERSION
                    or identity[1].get('value')!=123456789):
                raise RuntimeError('Exact mower identity required')
            record['queries']=identity.copy();persist()
            for name,major,minor in QUERIES[2:]:
                request=frame(session.channel,b'\0\xaf'+struct.pack('<HHH',major,minor,0))
                reply=await session.exchange(request,lambda p:
                    len(p)>=21 and p[10:16]==b'\1\xaf'+struct.pack('<HH',major,minor))
                if len(reply)!=int.from_bytes(reply[17:19],'little')+21:
                    raise RuntimeError('Getter response length differs')
                item=dict(name=name,result=reply[16])
                if reply[16]==0:
                    data=reply[19:-2]
                    if not 1<=len(data)<=4:raise RuntimeError('Getter value width differs')
                    item['value']=int.from_bytes(data,'little')
                record['queries'].append(item);persist()
        finally:
            await startup.close(client,session,record);persist()


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--execute',action='store_true')
    args=parser.parse_args();model_sha=definitions()
    if not args.execute:
        print('TWELVE_PIN_POLICY_GETTERS_VALIDATED_OFFLINE_NO_HARDWARE_ACCESS');return
    run=ROOT/'private/pin-policy-20261030'/('settings-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    run.mkdir(parents=True,exist_ok=False)
    record=dict(status='READ_ONLY_SETTINGS_PENDING',model_sha256=model_sha,
                source_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                limits='No PIN or change sent; Bluetooth linking may wake Main. No automatic retry.')
    try:
        asyncio.run(asyncio.wait_for(capture(run,record),60))
        record['status']='READ_ONLY_PIN_POLICY_SNAPSHOT_COMPLETE'
    except Exception as error:
        record.update(status='READ_ONLY_PIN_POLICY_SNAPSHOT_STOPPED',error=type(error).__name__+': '+str(error))
    (run/'result.json').write_text(json.dumps(record,indent=2)+'\n')
    print(record['status']);print(run)
    if record['status']!='READ_ONLY_PIN_POLICY_SNAPSHOT_COMPLETE':raise SystemExit(1)


if __name__=='__main__': main()
