"""Ordinary owner install/form or one public status read, offline by default.

No shared vendor credential, security-setting change or encryption operation.
The install reuses the qualified one-shot transaction with paced BLE writes.
"""
import argparse
import asyncio
from hashlib import sha256
import json
from pathlib import Path
import struct
import subprocess
import sys
import threading

import logging_network_status_package as package
import logging_network_status_release as release
from native_delivery_ble_complete import FileSession,flow_control
from record_json import save

install=package.isolated('native_delivery_install')
install.package,install.PRIVATE,install.__file__=release,package.PRIVATE,__file__
owner=install.owner
original_session=install.InstallSession


class PacedInstallSession(original_session):
    def __init__(self,client,item,**options):
        super().__init__(client,item,**options)
        # These exact pre-authorized fingerprint calls access storage too.
        # Live reads took24/30 seconds; use the existing60-second file budget.
        # This selects a deadline only and does not add an allowed request.
        self.inspection={entry for entry in self.allowed if entry[0]==(5826,1)}
        self.flow=flow_control(client.services.get_characteristic(install.WRITE).properties)

    async def exchange(self,*args):return await FileSession.exchange(self,*args)

    async def enter_pin(self):
        # The original private login loop bypasses the paced transport. Keep
        # its exact one-use arm/transaction guards and response semantics,
        # while using the characteristic's discovered flow control too.
        owner.require(self.pin_payload is not None,'No fresh owner PIN is armed.')
        key=((4664,4),self.pin_payload)
        first=len(self.report['sent_packets'])
        self.inspection.add(key)  # Same bounded60-second slow-operation budget.
        try:
            packet=install.frame(self.channel,b'\0\xaf'+struct.pack('<HHH',4664,4,2)+self.pin_payload)
            response=await FileSession.exchange(self,packet,lambda p:len(p)==21
                and p[10:16]==b'\1\xaf'+struct.pack('<HH',4664,4))
            owner.require(response[17:19]==b'\0\0','The owner login response has an unexpected length.')
            return response[16]
        finally:
            self.inspection.discard(key)
            for row in self.report['sent_packets'][first:]:
                if row.get('operation')==[4664,4]:row['payload']='REDACTED'
            self.pin_payload=None;self.armed=False


install.InstallSession=PacedInstallSession
GET,ARGUMENT=(4826,4),struct.pack('<2I',0x4c474e38,64)
FIELDS=('magic','version','backend_state','wifi_socket_state','cellular_socket_state','power_mode',
        'network_ready','auto_fota','wifi_socket_available','tls_enabled','logger_leases','foreign_leases',
        'pc_target_matches','callback_kind','blockers','external_available')
BLOCKERS=('foreign_lease','logger_lease','backend_not_idle','wifi_socket_not_idle','cellular_socket_not_idle',
          'power_not_active','network_not_ready','auto_fota_enabled','wifi_socket_unavailable','tls_on_or_unknown')


def decode(raw):
    owner.require(len(raw)==68,'Exact network status reply required.')
    values=struct.unpack('<17I',raw)
    owner.require(values[:3]==(64,0x314e4d52,1),'Network status schema differs.')
    result=dict(zip(FIELDS,values[1:]))
    owner.require(result['blockers']<1024 and result['logger_leases']+result['foreign_leases']<=3,
                  'Native status bounds differ.')
    result['blocked_by']=[name for bit,name in enumerate(BLOCKERS) if result['blockers']&(1<<bit)]
    result['atomic_snapshot']=False
    return result


class StatusSession(owner.CycleSession):
    def __init__(self,client):
        super().__init__(client);self.flow=flow_control(client.services.get_characteristic(install.WRITE).properties)
        self.inspection={entry for entry in self.allowed if entry[0]==(5826,1)}
        self.status_reads=0

    def prepare_request(self,packet):
        if install.valid_frame(packet) and packet[8]==1 and len(packet)>=20:
            op,data=tuple(struct.unpack_from('<HH',packet,12)),packet[18:-2]
            if op==GET:
                owner.require(self.identity_verified and self.image_verified and data==ARGUMENT
                              and self.status_reads==0,'Only one fixed status read after complete image proof.')
                self.status_reads+=1;self.allowed.add((op,data))
                try:return super().prepare_request(packet)
                finally:self.allowed.discard((op,data))
        return super().prepare_request(packet)

    async def exchange(self,*args):return await FileSession.exchange(self,*args)


async def read(run,record):
    item=package.assets('restore');persist=lambda:save(run/'result.json',record)
    device=install.BLEDevice(owner.ADDRESS,'AM440 iQ',None)
    async with install.BleakClient(device,timeout=12,pair=False,
            winrt={'use_cached_services':False,'address_type':'public'}) as client:
        session=StatusSession(client);record['transport']=session.report
        await client.start_notify(install.READ,session.receive)
        try:
            await asyncio.sleep(5);await owner.identity(session);record['hardware_contacted']=True
            await session.rpc((4674,2));record['before']=await owner.snapshot(session);record['blocks']=[]
            await owner.fingerprints(session,item['before'],record['blocks'],persist)
            record['network']=decode(await session.rpc(GET,ARGUMENT))
            record['status']='OWNER_NETWORK_STATUS_READ_ONLY_CAPTURED'
        finally:
            await session.close_link()
            response=bytes.fromhex(session.report.get('close_link_response',''))
            record['link_close_verified']=(install.valid_frame(response) and response[8]==0
                and response[10:-2]==b'\3\1'+session.channel.to_bytes(4,'little'))
            if client.is_connected:await client.stop_notify(install.READ)
            persist()
            if sys.exc_info()[0] is None:owner.require(record['link_close_verified'],'Link close unconfirmed; no replay.')


def read_once(run):
    run=run.resolve()
    owner.require(run.is_relative_to((package.PRIVATE/'reads').resolve()) and not run.exists(),'New private read required.')
    run.mkdir(parents=True)
    record=dict(status='OWNER_NETWORK_STATUS_PENDING',started_at=install.now(),hardware_contacted=False,
                pin_requests=0,ack_requests=0,firmware_requests=0,settings_requests=0,motion_requests=0,encryption_added=False)
    try:
        with owner.NativeOperationGate(threading.Lock(),owner.ReadOnlyJobs(owner.APP_PRIVATE/'observations.sqlite3'),
                                       owner.APP_PRIVATE/'native-activity.lock'):
            asyncio.run(asyncio.wait_for(read(run,record),240))
    except Exception as error:
        record.update(status='OWNER_NETWORK_STATUS_READ_STOPPED_NO_REPLAY',error_type=type(error).__name__)
    record['finished_at']=install.now();save(run/'result.json',record)
    print(json.dumps({k:record[k] for k in ('status','network') if k in record}))
    return int(record['status']!='OWNER_NETWORK_STATUS_READ_ONLY_CAPTURED')


update=package.isolated('native_delivery_form')
update.install,update.PRIVATE,update.__file__=install,package.PRIVATE,__file__


def execute_form(pin):
    try:
        document,execution=update.target(update.RUN)
        command=[str(install.ROOT/'tools/ble-venv/Scripts/python.exe'),'-B',__file__,'--execute',
                 '--mode',document['mode'],'--run',str(execution)]
        process=subprocess.Popen(command,stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                                 text=True,cwd=install.ROOT.parent,creationflags=subprocess.CREATE_NO_WINDOW)
        process.stdin.write(pin+'\n');process.stdin.close();pin=None
        exit_code=process.wait(timeout=1800)
        report=execution/'result.json';record=json.loads(report.read_bytes())
        update.form.STATE.update(phase='helper_exited',helperExitCode=exit_code,status=record['status'],report=str(report))
    except Exception as error:
        # The one-shot helper may still be running. Preserve uncertainty.
        update.form.STATE.update(phase='launcher_review_required',errorType=type(error).__name__)
    finally:
        pin=None
        update.form.save_state()


update.execute=execute_form


if __name__=='__main__':
    # Keep the existing installer CLI/gates. Only these additional explicit
    # paths can open a local form or read the fixed status structure.
    if '--read' in sys.argv:
        parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--read',action='store_true')
        parser.add_argument('--run',type=Path,required=True);args=parser.parse_args();raise SystemExit(read_once(args.run))
    elif '--prepare-form' in sys.argv or '--serve-form' in sys.argv:
        parser=argparse.ArgumentParser(description=__doc__)
        parser.add_argument('--prepare-form',action='store_true');parser.add_argument('--serve-form',action='store_true')
        parser.add_argument('--mode',choices=('diagnostic','restore'),default='diagnostic')
        parser.add_argument('--run',type=Path,required=True);args=parser.parse_args()
        if args.prepare_form:update.prepare(args.run,args.mode);print('OWNER_STATUS_FORM_PREPARED_NOT_OPENED')
        else:update.serve(args.run)
    else:raise SystemExit(install.main())
