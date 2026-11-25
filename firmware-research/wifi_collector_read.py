"""One authenticated saved-log copy using the accepted PIN-free C1 connection.

Reuse the qualified native file reader. Stop only the owned idle transfer
before BLE logout, then retain complete post-image/state verification.
"""
import asyncio
from copy import deepcopy
from hashlib import sha256
import inspect
import json
from pathlib import Path
import sys
import threading

import cached_radio_connection as base
from close_owned_wifi_probe import CleanupSession as StopMethod
from capture_firmware_preflight import status_snapshot
from paused_wifi_service_connection import admit
from record_json import save
from stock_wifi_service_install import durable_claim
import wifi_saved_collector_log as saved

scope=base.current.host.fixed.isolated('cached_radio_connection.py','_c1_authenticated_saved_log')
host=scope.host
host.PRIVATE=base.current.host.ROOT/'private/c1-saved-log-transfer-20261119/live'
host.PLAN,host.PLAN_DIGEST,host.CLAIM=(host.PRIVATE/n for n in ('network-plan.json','network-plan.sha256','attempt.json'))
REFERENCE=host.PRIVATE.parent/'reference'
PEER='192.168.50.20'
NAME='GenericDataCollector/Channel8/Configs/RoboMowerSplit_1.cbor.gzip'
DIGEST='832a38f9bb4d9743284dd60300455f540f7c44e0ec35a3c5452343ecd2d5062d'
require=host.require


def reference():
    result=json.loads((REFERENCE/'result.json').read_text());raw=(REFERENCE/'saved-reference.cbor.gzip').read_bytes()
    require(result['status']=='FRESH_BLE_CLOSED_COLLECTOR_REFERENCE_VERIFIED' and result['close_verified']
            and result['path']==NAME and len(raw)==325 and sha256(raw).hexdigest()==DIGEST,
            'Fresh exact BLE reference required, independently of old installer source seals')
    require(saved.split.capture.verify_segment(raw)['samples']==5,'Five actual stationary samples required')
    return {'path':NAME,'bytes':325,'sha256':DIGEST,'samples':5}


class Observer:
    def __init__(self,run,network):
        self.run=Path(run);self.network=scope.original.launcher.host.network(**network)
        self.target=network['bind'].encode().ljust(100,b'\0')+network['port'].to_bytes(2,'little')
        self.expected=reference()
        self.server=saved.Server(self.run,network['bind'],network['port'],PEER,self.expected,saved.service_key(saved.KEY_SOURCE))
        self.thread=None;self.started=self.closed=False
    async def start(self):
        require(not self.started and not self.closed,'Saved-log listener is one-shot')
        self.started=True;self.thread=threading.Thread(target=self.server.serve,daemon=True);self.thread.start()
        require(await asyncio.to_thread(self.server.ready.wait,5) and not self.server.error,'Listener did not become ready')
    async def result(self):
        require(self.started and not self.closed,'Listener is not active')
        await asyncio.to_thread(self.thread.join,65)
        require(not self.thread.is_alive() and not self.server.error,'Saved log transfer failed: '+str(self.server.error))
        result=json.loads((self.run/'wifi-log-result.json').read_text())
        raw=(self.run/'wifi-saved-log.cbor.gzip').read_bytes()
        require(result['status']==saved.SUCCESS and result['connections_accepted']==1
                and result['expected_mower_identity_matched'] and result['lan_login_level_verified']==2
                and result['lan_login_after_logout']==0 and result['durable_copy_verified']
                and len(raw)==325 and sha256(raw).hexdigest()==DIGEST,'Authenticated durable log copy incomplete')
        return {'status':'WIFI_VERSION_READ_VERIFIED','version':'40.16_Main-App-P21NA_112.3',
                'serial_number':123456789,'peer_ip':PEER,'saved_log_verified':True,
                'saved_bytes':len(raw),'saved_sha256':DIGEST,'samples':5,'tcp_login_levels':[0,2,0]}
    async def close(self):
        if self.closed:return
        self.server.stop.set()
        if self.thread is not None:
            await asyncio.to_thread(self.thread.join,5);require(not self.thread.is_alive(),'Saved-log listener did not stop')
        self.closed=True


parent=host.ConnectionSession


class ClosingConnection(parent):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs);self.stop_armed=self.stop_sent=False
        self.owned_cleanup=None
    def prepare_request(self,packet):
        if packet[8]==1 and len(packet)>=20 and packet[12:16]==bytes.fromhex('b0141300'):
            require(self.stop_armed and not self.stop_sent and not packet[18:-2],'One owned StopTransfer only')
            self.stop_sent=True;self.allowed.add(((5296,19),b''))
        return super().prepare_request(packet)
    async def service(self,major,minor,data=b''):
        if (major,minor)!=(4664,15) or not self.counts.get(((5296,8),b'')):
            return await super().service(major,minor,data)
        require(self.owned_cleanup is not None,'Owned connection cleanup context required')
        run,record,persist=self.owned_cleanup;primary=None;answer=None
        try:
            snapshot=await status_snapshot(self);record['initial_before_owned_stop']=snapshot;persist()
            rows=[q for q in snapshot.get('queries',[]) if q['name']=='Fota.GetConnectionStatus']
            connecting=(len(rows)==1 and rows[0]['result']==0 and
                        (rows[0].get('values') or {}).get('status',{}).get('value')==1)
            if connecting:
                record['pre_stop_connection_samples']=[]
                for _ in range(8):
                    raw=await super().service(5296,7);require(len(raw)==1 and raw[0] in (0,1,2),'Known settling state required')
                    record['pre_stop_connection_samples'].append(raw[0]);persist()
                    if raw[0] in (0,2):break
                    await asyncio.sleep(2)
                snapshot=await status_snapshot(self)
            record['before_owned_stop']=snapshot;persist();admit(snapshot,2,after=True)
            require(await super().service(5296,5)==scope.original.protocol.ORIGINAL,'Original endpoint required before owned stop')
            durable_claim(run/'stop-transfer-attempt.json',{'scope':'One StopTransfer for this owned idle saved-log connection; no replay'})
            self.stop_armed=True;record['stop_claimed']=True;persist()
            await StopMethod.stop_once(self);record['stop_acknowledged']=True;record['stop_connection_samples']=[];persist()
            for _ in range(8):
                raw=await super().service(5296,7);require(len(raw)==1 and raw[0] in (0,1,2),'Known connection status required')
                record['stop_connection_samples'].append(raw[0]);persist()
                if raw==b'\0':break
                await asyncio.sleep(2)
            require(record['stop_connection_samples'][-1]==0,'Owned disconnect unverified; do not repeat')
        except BaseException as error:primary=error
        finally:answer=await super().service(major,minor,data)
        if primary is not None:raise primary
        return answer


host.ConnectionSession=ClosingConnection
host.VersionObserver=Observer
original_check=host.check_connection


async def check(session,key,observer,record,persist):
    session.owned_cleanup=(observer.run.parent,record,persist)
    return await original_check(session,key,observer,record,persist)


host.check_connection=check
previous_prepared=host.prepared


def prepared(config):
    result=previous_prepared(config);result['status']='PIN_FREE_SERVICE_AUTHENTICATED_SAVED_LOG_TRANSFER_PREPARED'
    result['expected_log']=reference();result['peer_ip']=PEER
    for path in (REFERENCE/'result.json',REFERENCE/'saved-reference.cbor.gzip'):
        result.setdefault('data_proofs',{})[path.relative_to(base.current.host.ROOT.parent).as_posix()]=sha256(path.read_bytes()).hexdigest()
    for name in ('wifi_collector_read.py','test_wifi_collector_read.py','wifi_saved_collector_log.py','close_owned_wifi_probe.py'):
        result['sources']['firmware-research/'+name]=sha256((base.current.host.ROOT/name).read_bytes()).hexdigest()
    result['scope']='One fresh service-authenticated native TCP copy of325 bytes/5 historical stationary samples; BLE Service setup with no operator PIN. Exact endpoint restore, one owned idle StopTransfer, both link logouts and full before/after image gates. No mower file writes, acquisition, settings, firmware, reset or motion.'
    return result


host.prepared=prepared


def cleanup_snapshot_admit(snapshot, login=0):
    """Only owned abort cleanup admits Connecting; all other gates stay exact.

    The source snapshot remains unchanged. This is not a read, connection-open
    or programming admission rule. StopTransfer cancels our idle connection;
    its caller still requires a final native Disconnected observation.
    """
    checked=deepcopy(snapshot)
    rows=[q for q in checked.get('queries',[]) if q.get('name')=='Fota.GetConnectionStatus']
    require(len(rows)==1 and rows[0].get('result')==0,'One successful connection status required')
    field=(rows[0].get('values') or {}).get('status',{})
    value=field.get('value')
    require(type(value) is int and value in (0,1,2),'Known connection status required for owned cleanup')
    if value==1:field['value']=2
    admit(checked,login,after=True)
    return False


def owned_transfer():
    claim=json.loads(host.CLAIM.read_text())
    run=Path(claim['run']).resolve(strict=True)
    require(run.parent==host.PRIVATE.resolve(),'Only this saved-log attempt can be closed')
    require(claim['plan_sha256']==sha256(host.PLAN.read_bytes()).hexdigest(),'Owned network plan differs')
    result=json.loads((run/'result.json').read_text());t=result['transaction']
    wire=json.loads((run/'observer/wifi-log-result.json').read_text())
    require(result['status']=='SERVICE_VERSION_PROBE_UNCERTAIN' and t['endpoint_restored']
            and t['check_claimed'] and not t.get('stop_claimed')
            and t['lan_result']['saved_log_verified'] and t['lan_result']['saved_sha256']==DIGEST,
            'Only the completed saved-log transfer with unattempted stop is eligible')
    require(wire['status']==saved.SUCCESS and wire['durable_copy_verified']
            and wire['expected_mower_identity_matched'] and wire['lan_login_after_logout']==0
            and sha256((run/'observer/wifi-saved-log.cbor.gzip').read_bytes()).hexdigest()==DIGEST,
            'Authenticated saved bytes and LAN logout required')
    return run


def cleanup_scope():
    """Reuse the qualified one-shot abort/auth flow in a new owned phase."""
    h=base.current.host.fixed.isolated('close_owned_wifi_probe.py','_saved_log_owned_abort')
    run=owned_transfer();h.PRIVATE=run/'owned-cleanup'
    h.PLAN,h.AUTH,h.STOP=(h.PRIVATE/n for n in ('plan.json','authentication-attempt.json','stop-attempt.json'))
    h.admit_read=lambda snapshot,role,after=False:cleanup_snapshot_admit(snapshot,role)
    code=inspect.getsource(h.login.authenticate_fixed)
    require(code.count('trace.admit_challenge(')==2,'Exact authentication admission anchors required')
    namespace=dict(vars(h.login),cleanup_admit=cleanup_snapshot_admit)
    exec(compile(code.replace('trace.admit_challenge(','cleanup_admit('),
                 str(h.ROOT/'service_login_diagnostic.py')+'[owned-saved-log-abort]','exec'),namespace)
    h.authenticate=namespace['authenticate_fixed']

    def plan_data():
        proofs=(host.PLAN,host.CLAIM,run/'result.json',run/'observer/wifi-log-result.json',
                run/'observer/wifi-saved-log.cbor.gzip')
        return {'scope':'One fresh Service login and one StopTransfer for the completed owned saved-log copy. Idle Connecting/Connected can be cancelled; final Disconnected is mandatory. No transfer replay, firmware, restart, PIN or motion.',
                'sources':{n:sha256((h.ROOT/n).read_bytes()).hexdigest() for n in
                           set(h.login.SOURCES)|{'wifi_collector_read.py','test_wifi_collector_read.py','close_owned_wifi_probe.py'}},
                'proofs':{p.relative_to(h.ROOT.parent).as_posix():sha256(p.read_bytes()).hexdigest() for p in proofs}}

    def preparation():
        base.reviewed.accepted()
        require(json.loads(h.PLAN.read_text())==plan_data(),'Owned saved-log cleanup seal changed')
        require(not h.AUTH.exists() and not h.STOP.exists(),'Owned cleanup already attempted; never replay')
        return base.current.host.fixed.adapter().bundle('diagnostic',signed=True)['target']

    h.preparation=preparation
    return h,plan_data


def main(argv=None):
    args=list(sys.argv[1:] if argv is None else argv)
    if args in (['--prepare-owned-cleanup'],['--recover-owned-connection']):
        h,data=cleanup_scope()
        if args==['--prepare-owned-cleanup']:
            h.PRIVATE.mkdir(exist_ok=False)
            with h.PLAN.open('x',encoding='utf-8') as out:json.dump(data(),out,indent=2)
            print('OWNED_SAVED_LOG_ABORT_PREPARED_NO_HARDWARE');return 0
        return h.main(['--execute'])
    return scope.main(args)


if __name__=='__main__':raise SystemExit(main())
