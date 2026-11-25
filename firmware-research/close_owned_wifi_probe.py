"""End the owned idle Wi-Fi test session with one vendor StopTransfer RPC.

No connection start/redirect, firmware, PIN, setting, reset or motion. Admit
Connected only for this cleanup; the firmware installer still needs0.
"""
import argparse
import asyncio
from hashlib import sha256
import inspect
import json
import struct
import threading

import service_login_diagnostic as login
import current_radio_review as current
from paused_wifi_service_connection import admit as admit_read
from ble_status import frame,valid_frame
from ble_tls_trust_test import ORIGINAL
from record_json import save

ROOT=login.read.ROOT
PRIVATE=ROOT/'private/post-cleanup-radio-install-20261119/connection/close-owned-probe'
PLAN=PRIVATE/'plan.json'
AUTH=PRIVATE/'authentication-attempt.json'
STOP=PRIVATE/'stop-attempt.json'
PROBE=PRIVATE.parent/'service-version-20261119T143619241900Z/result.json'
require=login.require


def cleanup_admit(snapshot):
    admit_read(snapshot,0,after=True)
    # admit_read requires PIN-off and every other typed native condition;
    # its extra Connected state is appropriate only for closing this link.
    return False


code=inspect.getsource(login.authenticate_fixed)
require(code.count('trace.admit_challenge(')==2,'Exact auth admission anchors required')
namespace=dict(vars(login),cleanup_admit=cleanup_admit)
exec(compile(code.replace('trace.admit_challenge(','cleanup_admit('),str(ROOT/'service_login_diagnostic.py')+'[owned-idle-connection-cleanup]','exec'),namespace)
authenticate=namespace['authenticate_fixed']


class CleanupSession(login.LoginSession):
    def __init__(self,client,record,persist=lambda:None):
        super().__init__(client,record,persist);self.stop_armed=self.stop_sent=False
        self.allowed.add(((5296,5),b''))
    def prepare_request(self,packet):
        if valid_frame(packet) and packet[8]==1 and len(packet)>=20 and struct.unpack_from('<HH',packet,12)==(5296,19):
            require(self.stop_armed and not self.stop_sent and not packet[18:-2],'One freshly claimed no-argument StopTransfer only')
            self.stop_sent=True;self.allowed.add(((5296,19),b''))
        return super().prepare_request(packet)
    def reply_window(self,packet):
        operation=struct.unpack_from('<HH',packet,12) if packet[8]==1 and len(packet)>=20 else None
        return 60 if operation is not None and operation[0] in (4826,4956,5826) else super().reply_window(packet)
    async def stop_once(self):
        request=frame(self.channel,b'\0\xaf'+struct.pack('<HHH',5296,19,0))
        response=await self.exchange(request,lambda p:len(p)>=21 and p[10:16]==b'\1\xaf'+struct.pack('<HH',5296,19))
        require(len(response)==21 and response[16]==0,'StopTransfer acknowledgement unconfirmed; no retry')


def preparation():
    current.accepted();plan=json.loads(PLAN.read_text())
    for name,digest in plan['sources'].items():require(sha256((ROOT/name).read_bytes()).hexdigest()==digest,'Cleanup source changed: '+name)
    for name,digest in plan['proofs'].items():require(sha256((ROOT.parent/name).read_bytes()).hexdigest()==digest,'Cleanup evidence changed: '+name)
    probe=json.loads(PROBE.read_text())['transaction']
    require(probe['lan_result']['serial_number']==123456789 and probe['endpoint_restored'] and probe['logout_verified'],
            'Owned verified identity probe with restored endpoint/logout required')
    require(not AUTH.exists() and not STOP.exists(),'Owned cleanup already attempted; never replay')
    return current.install.host.fixed.adapter().bundle('diagnostic',signed=True)['target']


async def execute(record,image):
    def persist():save(PRIVATE/'result.json',record)
    async with login.read.BleakClient(login.read.BLEDevice(login.read.address(),'AM440 iQ',None),timeout=12,pair=False,
                                    winrt={'use_cached_services':False,'address_type':'public'}) as client:
        s=CleanupSession(client,record,persist);await client.start_notify(login.read.READ,s.receive)
        try:
            await asyncio.sleep(10)
            await authenticate(s,PRIVATE,record,persist,image,login.service_key(login.KEY_SOURCE),claim=AUTH,
                               plan_digest=sha256(PLAN.read_bytes()).hexdigest(),required_pin=False)
            record['immediate_before']=await login.read.status_snapshot(s);admit_read(record['immediate_before'],2,after=True)
            require(await s.service(5296,5)==ORIGINAL,'Vendor endpoint differs; no StopTransfer')
            login.trace.durable_claim(STOP,{'scope':'One StopTransfer for our idle test connection; no stage/reset/replay','plan_sha256':sha256(PLAN.read_bytes()).hexdigest()})
            s.stop_armed=True;record['stop_claimed']=True;persist();await s.stop_once();record['stop_acknowledged']=True;persist()
            record['connection_samples']=[]
            for _ in range(8):
                raw=await s.service(5296,7);require(len(raw)==1 and raw[0] in (0,1,2),'Known connection status required')
                record['connection_samples'].append(raw[0]);persist()
                if raw==b'\0':break
                await asyncio.sleep(2)
            record['after']=await login.read.status_snapshot(s);admit_read(record['after'],2,after=True)
        finally:
            if s.signature_sent:
                role=await s.service(4664,0)
                require(role in (b'\0',b'\2'),'Unexpected cleanup role')
                if role==b'\2':await s.service(4664,15)
                require(await s.service(4664,0)==b'\0','Public logout required')
                record['public_logout_verified']=True
                raw=await s.service(4664,22);record['attempts_after']=list(struct.unpack('<4I',raw))
                require(record['attempts_after']==record['attempts_before'],'Auth counters changed')
            await s.close_link();record['close_verified']='close_link_response' in s.report
            if client.is_connected:await client.stop_notify(login.read.READ)
            persist()
    require(record.get('stop_acknowledged') and record['connection_samples'][-1]==0,'Stop acknowledged but disconnect not verified; do not repeat')
    record['status']='OWNED_IDLE_WIFI_TRANSFER_STOP_ACK_AND_DISCONNECT_VERIFIED';persist()


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--execute',action='store_true');args=parser.parse_args(argv)
    if not args.execute:print('OFFLINE_OWNED_IDLE_TRANSFER_CLEANUP_NO_HARDWARE');return 0
    image=preparation();PRIVATE.mkdir(exist_ok=True)
    with login.read.NativeOperationGate(threading.Lock(),login.read.ReadOnlyJobs(login.read.APP_PRIVATE/'observations.sqlite3'),login.read.APP_PRIVATE/'native-activity.lock'):
        record={'status':'OWNED_IDLE_TRANSFER_CLEANUP_PENDING','blocks':[],'firmware_actions':0,'restart_commands':0,'pin_requests':0,'motion_requests':0,'settings_writes':0,'connection_requests':0}
        try:asyncio.run(asyncio.wait_for(execute(record,image),240));code=0
        except Exception as error:record.update(status='OWNED_IDLE_TRANSFER_CLEANUP_STOPPED_NO_RETRY',error=type(error).__name__+': '+str(error));code=1
        save(PRIVATE/'result.json',record);print(json.dumps({'status':record['status'],'connection_samples':record.get('connection_samples')}));return code


if __name__=='__main__':raise SystemExit(main())
