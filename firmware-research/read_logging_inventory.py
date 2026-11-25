"""Fixed read-only collector, resource and network inventory for logging.

Requires the exact installed logging-access image and its retired installer.
No setting, acquisition, backend connection, firmware or movement command.
"""
import argparse
import asyncio
from hashlib import sha256
import json
from pathlib import Path
import struct
import threading

import logging_access_install as install
import logging_access_execute as execution
import logging_startup_review as review
import logging_install_finalization as finalization
import prepare_logging_access as policy
import read_collector_management as collector
import decode_collector_capture as decoder
import service_login_diagnostic as login
from ble_status import valid_frame,frame
from record_json import save

ROOT=policy.native.ROOT
PRIVATE=install.PRIVATE/'inventory'
PLAN=PRIVATE/'plan.json';AUTH=PRIVATE/'authentication-attempt.json'
require=login.require
FIXED={op:({'empty':{b''},'channel':{struct.pack('<I',8)},
            'backend':{bytes([i]) for i in range(5)},
            'socket':{struct.pack('<I',i) for i in range(8)},
            'settings':set(policy.settings.READ_ARGUMENTS)}[shape]) for op,(shape,_) in policy.READS.items()}


class InventorySession(login.LoginSession):
    exchange_limit=480
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.total_rpc=0
        self.allowed.update((op,data) for op,values in FIXED.items() for data in values)
    def prepare_request(self,packet):
        require(valid_frame(packet),'Valid inventory request required')
        if packet[8]==1:
            self.total_rpc+=1;require(self.total_rpc<=480,'Fixed inventory RPC ceiling exceeded')
            op=struct.unpack_from('<HH',packet,12);data=packet[18:-2]
            if op in FIXED:
                require(packet[10]==0 and data in FIXED[op]
                        and len(data)==int.from_bytes(packet[16:18],'little'),'Outside fixed read-only inventory arguments')
                # Legacy authentication retains its own224 bound; this separate
                # ceiling includes the explicitly allowlisted extra reads.
                return login.PreflightSession.prepare_request(self,packet)
        return super().prepare_request(packet)
    async def read(self,op,data=b''):
        require(data in FIXED.get(op,()),'Only fixed inventory reads permitted')
        request=frame(self.channel,b'\0\xaf'+struct.pack('<HHH',*op,len(data))+data)
        reply=await self.exchange(request,lambda p:len(p)>=21 and p[10:16]==b'\1\xaf'+struct.pack('<HH',*op))
        require(len(reply)==21+int.from_bytes(reply[17:19],'little'),'Inventory reply framing differs')
        return reply[16],reply[19:-2]


def owned_install():
    runner,_=execution.host.adapter(execution.host.PRIVATE,{'mode':'diagnostic'});claim=runner.claim('diagnostic')
    run=Path(json.loads(claim.read_text())['run']).resolve(strict=True)
    require(run.parent==execution.host.PRIVATE.resolve(),'Owned logging-access install required')
    finalization.accepted()
    record=json.loads(review.h.REVIEW.read_text())
    require(record['stage_retirement_acknowledged'] and record['final_login_level']=='00',
            'Verified logging-access startup, full image and stage retirement required')
    image=runner.bundle('diagnostic',signed=True)['target']
    require(sha256(image).hexdigest()==install.DIAG_SHA,'Exact logging-access target required')
    return run,image


def plan_data():
    policy.audit_model();execution.preparation();run,image=owned_install()
    names=set(login.SOURCES)|{'read_logging_inventory.py','test_read_logging_inventory.py',
                               'prepare_logging_access.py','read_collector_management.py',
                               'logging_startup_review.py','test_logging_startup_review.py','logging_install_finalization.py'}
    proofs=(run/'result.json',review.h.REVIEW,finalization.ACCEPTANCE)
    return {'target_sha256':sha256(image).hexdigest(),
            'sources':{n:sha256((ROOT/n).read_bytes()).hexdigest() for n in names},
            'proofs':{p.relative_to(ROOT.parent).as_posix():sha256(p.read_bytes()).hexdigest() for p in proofs},
            'scope':'One fixed Service read-only inventory: two collector-settings sweeps, own channel status/resources, backend and network declarations. No start/configuration/network/firmware/motion changes.'}


async def execute(record,image):
    persist=lambda:save(PRIVATE/'result.json',record)
    model=decoder.model();methods=decoder.method_index(model);types={t['name']:t for t in model['types']}
    async with login.read.BleakClient(login.read.BLEDevice(login.read.address(),'AM440 iQ',None),timeout=12,pair=False,
                                   winrt={'use_cached_services':False,'address_type':'public'}) as client:
        session=InventorySession(client,record,persist)
        await client.start_notify(login.read.READ,session.receive)
        try:
            await asyncio.sleep(5)
            await login.authenticate_fixed(session,PRIVATE,record,persist,image,login.service_key(login.KEY_SOURCE),
                    claim=AUTH,plan_digest=sha256(PLAN.read_bytes()).hexdigest(),required_pin=False)

            async def get(op,data=b''):
                if len(record['reads'])%16==0:await login.read.keep_awake(session)
                code,raw=await session.read(op,data)
                row={'operation':list(op),'arguments_hex':data.hex(),'result':code,'bytes':len(raw),'reply_hex':raw.hex()}
                record['reads'].append(row);persist()
                if code==0:
                    method,=methods[op]
                    try:row['fields']=decoder.response_fields(method,raw,types)
                    except ValueError as e:row['decode_error']=str(e)
                persist();return code,raw

            for op in policy.native.GLOBAL_GETTERS:await get(op)
            channel=struct.pack('<I',8)
            await get((5412,11),channel);code,used=await get((5412,12),channel)
            await get((5412,19),channel)
            if code==0 and used==b'\1':await get((5412,7),channel);await get((5612,0),channel)
            for op in ((4512,9),(5776,0),(5092,0)):await get(op)
            for backend in range(5):
                for minor in (2,4,17,19,22):await get((5090,minor),bytes([backend]))
            for sock in range(8):
                for minor in (3,4,8):await get((5092,minor),struct.pack('<I',sock))
            sweeps=[]
            for _ in range(2):
                records=[]
                for chunks in policy.settings.RECORD_CHUNKS:
                    parts=[]
                    for offset,width in chunks:
                        code,raw=await get((4804,2),struct.pack('<III',0x292,offset,width))
                        require(code==0 and len(raw)==40 and not any(raw[width:]),'Complete padded settings slice required')
                        parts.append(raw[:width])
                    records.append(b''.join(parts).hex())
                sweeps.append(records)
            require(sweeps[0]==sweeps[1],'Collector settings changed between sweeps')
            record['settings_records']=sweeps[0]
            record['after']=await login.read.status_snapshot(session)
            require(login.trace.admit_quiescent(record['after'],2) is False,
                    'Final idle PIN-off state must retain our Service role until logout')
            record['status']='LOGGING_NATIVE_SETTINGS_BACKEND_AND_RESOURCE_INVENTORY_VERIFIED'
        finally:
            if session.signature_sent:
                await session.service(4664,15)
                require(await session.service(4664,0)==b'\0','Public logout required')
                record['public_logout_verified']=True
            await session.close_link();record['close_verified']='close_link_response' in session.report
            if client.is_connected:await client.stop_notify(login.read.READ)
            persist()


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    action=parser.add_mutually_exclusive_group();action.add_argument('--prepare',action='store_true');action.add_argument('--execute',action='store_true')
    args=parser.parse_args(argv)
    if args.prepare:
        PRIVATE.mkdir(exist_ok=False)
        with PLAN.open('x') as f:json.dump(plan_data(),f,indent=2)
        print('READ_ONLY_LOGGING_INVENTORY_PREPARED');return 0
    if not args.execute:print('OFFLINE_LOGGING_INVENTORY_NO_HARDWARE');return 0
    require(json.loads(PLAN.read_text())==plan_data() and not AUTH.exists(),'Fresh sealed inventory required; no replay')
    _,image=owned_install()
    with login.read.NativeOperationGate(threading.Lock(),login.read.ReadOnlyJobs(login.read.APP_PRIVATE/'observations.sqlite3'),login.read.APP_PRIVATE/'native-activity.lock'):
        record={'status':'LOGGING_INVENTORY_PENDING','reads':[],'blocks':[],'firmware_actions':0,'settings_writes':0,'motion_requests':0,'pin_requests':0}
        try:asyncio.run(asyncio.wait_for(execute(record,image),360));code=0
        except Exception as error:record.update(status='LOGGING_INVENTORY_STOPPED_NO_RETRY',error=type(error).__name__+': '+str(error));code=1
        save(PRIVATE/'result.json',record);print(json.dumps({'status':record['status'],'reads':len(record['reads'])}));return code


if __name__=='__main__':raise SystemExit(main())
