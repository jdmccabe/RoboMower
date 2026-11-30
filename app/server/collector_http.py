"""Explicit, data-only native HTTP delivery into the existing PC log inbox.

No Bluetooth, PIN, mower command or firmware installation. The local plan pins
an expected owner image; file HMAC authenticates the upload, not remote firmware
attestation. The separate native RPC receiver retains all its image checks.
"""
from datetime import datetime,timezone
from hashlib import sha256
import ipaddress
import json
import os
from pathlib import Path
import struct
import threading
from .collector_listener import CollectorListener as StatusBase,image_matches_profile
from .collector_store import CollectorStore,CollectorProfile
from .collector_runtime import ObservedDataLink
from .collector_link import deliver
from .onboard_host import DATABASE,read_profile
from .onboard_receiver import receiver_address,server
from .onboard_store import DeviceProfile,OnboardStore
PLAN,IMAGE='native-http-delivery-v2.json','native-http-image-v2.bin'
# Only the installed, independently read-back image has this data-selector contract.
FRAMED_IMAGE_SHA='b9348746724d78de116f353037a72aa961be58ca7f52534061d21992be606123'
FRAMED_HOLD='native-framed-paused'
HOOKS=((0x0806F044,0x081EFD00,bytes.fromhex('38b50428')),
       (0x08070718,0x081EFD20,bytes.fromhex('2de9f041')),
       (0x081F15EC,0x081EFD40,bytes.fromhex('2de9f04f')),
       (0x081EA948,None,None))

def require(value,message):
    if not value:raise ValueError(message)

def branch_target(image,at):
    offset=at-0x08000000
    a,b=struct.unpack_from('<HH',image,offset)
    require(a&0xF800==0xF000 and b&0xD000==0x9000,'Expected a fixed native HTTP jump.')
    sign=a>>10&1;j1=b>>13&1;j2=b>>11&1
    delta=(sign<<24)|((1^(j1^sign))<<23)|((1^(j2^sign))<<22)|((a&1023)<<12)|((b&2047)<<1)
    if sign:delta-=1<<25
    return at+4+delta

def check_image(image,profile):
    image_matches_profile(image,profile)
    targets=[]
    for at,trampoline,prefix in HOOKS:
        target=branch_target(image,at)
        require(0x081EC000<=target<0x081EFD00,'Native HTTP hook leaves its expected annex.')
        targets.append(target)
        if trampoline is not None:
            require(image[trampoline-0x08000000:trampoline-0x08000000+4]==prefix and
                    branch_target(image,trampoline+4)==at+4,'Native HTTP original-handler trampoline differs.')
    require(len(set(targets))==4,'Native HTTP hook entrypoints are not distinct.')

def check_peer(profile,peer,port):
    address=receiver_address(peer)
    require(str(address)==peer and address.is_loopback==ipaddress.ip_address(profile.bind).is_loopback,'Invalid HTTP peer scope.')
    require(type(port) is int and 1024<=port<=65535 and port!=profile.port,'Use a distinct native HTTP receiver port.')

def commission(root,image,expected_sha256,peer,port,*,protect=None):
    """Write a separate local plan only. Never enable a listener or touch mower."""
    root=Path(root);profile=read_profile(root,**({'protect':protect} if protect else {}))
    check_image(image,profile);check_peer(profile,peer,port)
    require(sha256(image).hexdigest()==expected_sha256,'Expected HTTP image digest differs.')
    require(not (root/PLAN).exists() and not (root/IMAGE).exists(),'HTTP delivery is already commissioned.')
    document=dict(version=1,device=profile.device.hex(),serial=profile.serial,
                  image_sha256=expected_sha256,peer=peer,port=port)
    with (root/IMAGE).open('xb') as out:out.write(image);out.flush();os.fsync(out.fileno())
    with (root/PLAN).open('x',encoding='utf-8',newline='\n') as out:
        json.dump(document,out,indent=2);out.write('\n');out.flush();os.fsync(out.fileno())
    return dict(configured=True,transport='native-http',image_sha256=expected_sha256)

def load_plan(root,*,protect=None):
    root=Path(root)
    require((root/PLAN).stat().st_size<=2048 and (root/IMAGE).stat().st_size==0x200000,'HTTP plan files exceed bounds.')
    profile=read_profile(root,**({'protect':protect} if protect else {}))
    raw=(root/PLAN).read_bytes();require(0<len(raw)<=2048,'Invalid HTTP plan length.')
    doc=json.loads(raw)
    require(set(doc)=={'version','device','serial','image_sha256','peer','port'} and
            type(doc['version']) is int and doc['version']==1 and type(doc['serial']) is int and
            doc['serial']==profile.serial and doc['device']==profile.device.hex(),'HTTP plan identity differs.')
    image=(root/IMAGE).read_bytes()
    require(sha256(image).hexdigest()==doc['image_sha256'],'HTTP plan image differs.')
    check_image(image,profile);check_peer(profile,doc['peer'],doc['port'])
    return profile,image,doc

class FramedObservedDataLink(ObservedDataLink):
    """Bounded control diagnostics without modifying the sealed native runtime."""
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.receive_trace=[];self.last_receive=None
    def receive(self,deadline):
        packet=super().receive(deadline)
        metadata=self.last_received_metadata
        summary={k:metadata[k] for k in ('control','kind','bytes','operation','result') if k in metadata}
        summary.update(on_main=metadata['channel']==self.channel,
                       on_remote=metadata['channel'] in self.remote_endpoints)
        self.last_receive=summary
        if len(self.receive_trace)<16:self.receive_trace.append(summary)
        return packet
    def diagnostic(self):
        return dict(super().diagnostic(),last_receive=self.last_receive,receive_trace=list(self.receive_trace))

class CollectorHttpListener(StatusBase):
    def __init__(self,root,*,protect=None):
        super().__init__(root,protect=protect)
        self.native_session_lock=threading.Lock()
        self.update(transport='native-http',connections=0,active_uploads=0,completed_connections=0,
            duplicate_files=0,rejected_peer_connections=0,rejected_uploads=0,
            image_attested=False,expected_image_sha256=None,last_wire_shape=None,last_wire_at=None,last_wire_metadata=None,
            native_framed_enabled=False,native_sessions=0,native_completed=0,last_native_diagnostic=None,last_native_failure=None)
    def observe(self,event):
        if self.stop.is_set():return
        at=datetime.now(timezone.utc).isoformat()
        # One lock covers read-modify-write counters from all four workers.
        with self.lock:
            current=self.snapshot;kind=event['event']
            if kind=='started':
                current['connections']+=1;current['active_uploads']+=1
                current.update(state='receiving',message='Receiving onboard logs over Wi-Fi.')
            elif kind=='wire_shape':
                if event.get('kind') in ('empty','http_prefix','native_frame_prefix','tls_prefix','other_prefix','no_data'):
                    metadata={k:event[k] for k in ('native_header_valid','frame_bytes','control','opcode','target_type','full_frame_valid','native_payload_http','native_internal_endpoint','custom_http_endpoint')
                        if k in event and type(event[k]) in (bool,int) and 0<=event[k]<=0xffffffff}
                    current.update(last_wire_shape=event['kind'],last_wire_at=at,last_wire_metadata=metadata)
            elif kind=='committed':
                current['session_files']+=event['new_files'];current['session_samples']+=event['new_samples']
                current['duplicate_files']+=event['duplicate_files'];current['completed_connections']+=1
                current.update(last_received_at=at,last_error=None)
            elif kind=='rejected_peer':current['rejected_peer_connections']+=1
            elif kind=='rejected':
                current['rejected_uploads']+=1;current['last_error']='upload_'+event['reason']
            elif kind=='finished':
                current['active_uploads']=max(0,current['active_uploads']-1)
                if not current['active_uploads']:current.update(state='waiting',message='Waiting for the mower to upload saved logs.')
    def receive_native(self,connection,profile,image,store,profiles):
        # One native reader at a time shares the immutable saved-file adapter.
        # No queued retry; a duplicate is handled only on a later connection.
        if not self.native_session_lock.acquire(blocking=False):return
        link=None
        try:
            with self.lock:self.snapshot['native_sessions']+=1
            link=FramedObservedDataLink(connection,seconds=25,stop=self.stop,defer_backend_registration=True)
            result=deliver(link,profile.serial,image,store,profiles,max_files=1)
            if result['files']:
                self.observe(dict(event='committed',**{k:result[k] for k in ('new_files','new_samples','duplicate_files')}))
            else:
                with self.lock:self.snapshot['completed_connections']+=1
            with self.lock:
                self.snapshot.update(native_completed=self.snapshot['native_completed']+1,
                    last_native_diagnostic=link.diagnostic(),last_native_failure=None)
        except Exception as error:
            with self.lock:
                self.snapshot.update(last_native_diagnostic=link.diagnostic() if link is not None else None,
                    last_native_failure=type(error).__name__,last_error='native_transfer_incomplete')
        finally:self.native_session_lock.release()

    def start(self):
        require(self.thread is None and not self.stop.is_set(),'HTTP listener lifecycle is one-use.')
        if not (self.root/PLAN).is_file():self.ready.set();return
        try:
            profile,image,doc=load_plan(self.root,protect=self.protect);self.mower_id=profile.mower_id
            store=CollectorStore(self.root/DATABASE)
            collector_profiles={profile.device:CollectorProfile(profile.mower_id,profile.serial,profile.secret)}
            framed=doc['image_sha256']==FRAMED_IMAGE_SHA and not (self.root/FRAMED_HOLD).exists()
            session=(lambda connection:self.receive_native(connection,profile,image,store,collector_profiles)) if framed else None
            self.listener=server(profile.bind,doc['port'],OnboardStore(self.root/DATABASE),
                {profile.device:DeviceProfile(profile.mower_id,profile.secret)},
                collector_store=store,collector_profiles=collector_profiles,
                native_cleartext=True,native_peer=doc['peer'],observe=self.observe,native_session=session)
            self.update(configured=True,state='waiting',message='Waiting for the mower to upload saved logs.',
                        expected_image_sha256=doc['image_sha256'],native_framed_enabled=framed)
            self.thread=threading.Thread(target=self.serve,daemon=True);self.thread.start()
        except Exception:
            if self.listener is not None:self.listener.server_close()
            self.update(state='blocked',last_error='receiver_setup',message='The Wi-Fi log receiver could not start. Check its saved setup.')
            self.ready.set()
    def serve(self):
        self.ready.set()
        try:self.listener.serve_forever(poll_interval=.2)
        except OSError:
            if not self.stop.is_set():self.update(state='blocked',last_error='listener_closed',message='The Wi-Fi log receiver stopped unexpectedly.')
        finally:
            self.listener.server_close()
            if self.stop.is_set():self.update(state='stopped',message='Onboard receiver stopped.')
    def close(self):
        self.stop.set()
        if self.thread is not None:
            self.listener.shutdown();self.listener.server_close();self.thread.join(timeout=3)
            if self.thread.is_alive():self.update(state='blocked',last_error='close_pending',message='The Wi-Fi log receiver is still closing.')
