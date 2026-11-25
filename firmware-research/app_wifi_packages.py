"""Authenticated fixed-package LAN transfer primitives; no listener or BLE trigger.

Reuses the accepted native handshake, service challenge and isolated signed-file
uploader. A round writes one exact package/signature pair and leaves independent
Bluetooth readback pending. It never stages, restarts or selects a server endpoint.
"""
from types import MappingProxyType,SimpleNamespace
import struct
import socket
import threading
import time

from wifi_file_probe import Wire
from wifi_saved_collector_log import SavedWire,authenticate
import verified_worker_upload as accepted

require=accepted.package.require


class PackageServer:
    """One bounded peer and one fixed pair; never retry an accepted connection."""
    def __init__(self,network,mode,key):
        self.network=dict(network);self.mode=mode;self.key=key
        self.ready=threading.Event();self.finished=threading.Event();self.stop=threading.Event()
        self.error=None;self.report={};self.events=[]
    def record(self,**event):self.events.append(event)
    def serve(self):
        try:
            with socket.socket() as listener:
                listener.bind((self.network['bind'],self.network['port']));listener.listen(1);listener.settimeout(.5)
                self.ready.set();deadline=time.monotonic()+120;rejected=0
                while not self.stop.is_set() and time.monotonic()<deadline and rejected<8:
                    try:connection,peer=listener.accept()
                    except socket.timeout:continue
                    if peer[0]!=self.network['client_ip']:
                        connection.close();rejected+=1;continue
                    with connection:
                        connection.settimeout(.5)
                        wire=PackageWire(connection,self,time.monotonic()+45,self.mode)
                        try:wire.upload(self.key,self.report)
                        finally:self.report.update(requests=wire.total_requests,tx=wire.tx,rx=wire.rx)
                    return
                raise TimeoutError('No admitted mower connection in the bounded upload window.')
        except Exception as error:self.error=type(error).__name__;self.report['error']=self.error
        finally:self.ready.set();self.finished.set()


class IdentityChannel:
    """Separate the accepted 29-request auth budget from bulk file requests."""
    def __init__(self,wire):self.wire=wire;self.requests=0
    def __getattr__(self,name):return getattr(self.wire,name)
    @property
    def transaction(self):return self.wire.transaction
    @transaction.setter
    def transaction(self,value):self.wire.transaction=value


class PackageWire(Wire):
    def __init__(self,conn,server,deadline,mode):
        require(mode in ('diagnostic','restore'),'Choose one qualified fixed package mode.')
        self.spec=accepted.signed_bundle(mode)
        self.contents=MappingProxyType(dict(self.spec['files']))
        self.paths={name.encode():name for name in self.contents}
        super().__init__(conn,server,deadline)
        self.identity_channel=IdentityChannel(self)
        self.authenticated=False;self.auth_in_progress=False;self.logout_attempted=False;self.logging_out=False
        self.round_started=False;self.failed=False;self.handshake_done=False
        self.filesystem=False;self.volumes=False;self.capacity=False;self.maximum=0
        self.listings={};self.handles={};self.absent=set();self.owned=set();self.closed=set()
        self.diagnostics={}

    @property
    def total_requests(self):return self.requests+self.identity_channel.requests

    def handshake(self):
        require(not self.handshake_done,'A LAN handshake cannot be replayed.')
        super().handshake();self.handshake_done=True

    def identity(self,major,minor,data=b''):
        require(self.handshake_done and self.total_requests<1800,'No admitted LAN link or request budget exhausted.')
        require(self.auth_in_progress or self.logging_out and (major,minor) in ((4664,15),(4664,0)),
                'Identity/auth requests belong only to the one authentication or logout sequence.')
        return SavedWire.identity(self.identity_channel,major,minor,data)

    def file_name(self,data,prefix=b'\0'):
        require(isinstance(data,bytes) and data.startswith(prefix) and data.endswith(b'\0'),'Malformed fixed file path.')
        raw=data[len(prefix):-1];require(raw in self.paths,'Path is outside the selected signed pair.')
        return self.paths[raw]

    def rpc(self,major,minor,data):
        require(self.authenticated and self.handshake_done and isinstance(data,bytes),'Authenticate before file access.')
        require(self.total_requests<1800,'LAN request budget exhausted.')
        require(not self.failed or major==4826 and minor in (3,7,11,12,13),'A failed file request permits cleanup only; no replay.')
        name=handle=entry=None
        if (major,minor)==(4956,0):require(data==b'\0','Only filesystem volume zero is supported.')
        elif major==4826 and minor in (0,1,26):require(data==b'','Unexpected filesystem getter arguments.')
        elif major==4826 and minor==11:
            name=self.file_name(data)
        elif major==4826 and minor in (12,13):
            require(data in self.listings,'Unknown listing handle.')
            handle=data;entry=self.listings[handle]
            if minor==12:del self.listings[handle]  # Lost close acknowledgement is never replayed.
        elif major==4826 and minor==2:
            require(len(data)>=6,'Malformed file open.')
            name=self.file_name(data,prefix=data[:5]);flags=data[:5]
            if flags==b'\0\0\1\1\1':
                require(self.filesystem and self.volumes and self.capacity and self.maximum and name in self.absent
                    and name not in self.owned,'Create requires capacity, absence and a fresh owned path.')
                self.owned.add(name)  # An interrupted open may already have created it.
            else:require(flags==b'\0\1\0\0\0' and name in self.closed,'Only a completed own file may be reopened read-only.')
        elif major==4826 and minor in (3,4,5):
            require(len(data)>=4 and data[:4] in self.handles,'Unknown file handle.')
            handle=data[:4];entry=self.handles[handle];name=entry['name']
            if minor==3:
                require(len(data)==4,'Unexpected close arguments.');del self.handles[handle]
            elif minor==5:
                require(entry['mode']=='write' and len(data)>=8,'Only the owned write handle can receive bytes.')
                size=int.from_bytes(data[4:8],'little');offset=entry['offset']
                require(1<=size<=self.maximum and len(data)==size+8 and offset+size<=len(self.contents[name])
                    and data[8:]==self.contents[name][offset:offset+size],'Only the next exact signed bytes can be written.')
            else:
                require(entry['mode']=='read' and len(data)==8 and 1<=int.from_bytes(data[4:],'little')<=1800,'Invalid bounded own-file read.')
        elif major==4826 and minor==7:
            name=self.file_name(data);require(name in self.owned,'Only a path created by this round can be removed.')
        else:raise RuntimeError('Outside fixed package filesystem operations.')
        write=None
        if (major,minor)==(4826,5):
            write={'name':name,'offset':entry['offset'],'requested_bytes':len(data)-8,
                'response_received':False,'native_result':None,'reply_bytes':None,
                'returned_length':None,'acknowledged':False}
            self.diagnostics['last_write']=write
        try:
            code,body=Wire.rpc(self,major,minor,data)
            if write is not None:
                write.update(response_received=True,native_result=code,reply_bytes=len(body),
                    returned_length=int.from_bytes(body,'little') if len(body)==4 else None,
                    acknowledged=code==0 and body==data[4:8])
            if (major,minor)==(4956,0):
                self.diagnostics['capacity_response']={'native_result':code,'reply_bytes':len(body)}
                if len(body)==28:
                    self.diagnostics['storage']=dict(zip(('total','used','blocks','free_blocks',
                        'allocated_pages','deleted_pages','retval'),struct.unpack('<6Ii',body)))
                require(code==0 and len(body)==28,'Malformed capacity response.')
                total,used,_,free,_,_,result=struct.unpack('<6Ii',body)
                require(result==0 and 0<used<=total and total-used>=sum(map(len,self.contents.values()))+512*1024 and free>=4,
                    'Insufficient verified capacity.')
                self.capacity=True
            elif minor in (0,1,26):
                expected={0:b'\1',1:b'\1\0\0\0\0'}
                if minor==26:
                    require(code==0 and len(body)==4 and 256<=int.from_bytes(body,'little')<=4096,'Unexpected write limit.')
                    self.maximum=min(1800,int.from_bytes(body,'little'))
                    self.diagnostics['write_limit']={'native_bytes':int.from_bytes(body,'little'),'used_bytes':self.maximum}
                else:
                    require(code==0 and body==expected[minor],'Filesystem/volume response differs.')
                    if minor==0:self.filesystem=True
                    else:self.volumes=True
            elif minor==11:
                require(code==0 and len(body)==4 and body not in self.listings,'Listing open differs.')
                self.listings[body]={'name':name,'empty':False}
            elif minor==13:
                if code==1 and not body:entry['empty']=True
            elif minor==12:
                require(code==0 and not body,'Listing close differs.')
                if entry['empty']:self.absent.add(entry['name'])
            elif minor==2:
                require(code==0 and len(body)==4 and body not in self.handles,'File open differs.')
                self.handles[body]={'name':name,'mode':'write' if data[:5]==b'\0\0\1\1\1' else 'read','offset':0}
            elif minor==5:
                require(code==0 and body==data[4:8],'Write acknowledgement differs; no replay.')
                entry['offset']+=len(data)-8
            elif minor==4:
                size=int.from_bytes(data[4:],'little');expected=self.contents[name][entry['offset']:entry['offset']+size]
                require(code==0 and body==struct.pack('<I',len(expected))+expected,'Signed-file readback differs.')
                entry['offset']+=len(expected)
            elif minor==3:
                require(code==0 and not body,'File close differs; no replay.')
                if entry['mode']=='write':
                    if entry['offset']==len(self.contents[name]):self.closed.add(name)
                    else:require(self.failed,'An incomplete write cannot be retained.')
            elif minor==7:require(code==0 and not body,'Own-file cleanup differs.')
            return code,body
        except Exception:
            self.failed=True;raise

    def upload(self,key,report):
        require(not self.round_started,'A package upload round cannot be replayed.')
        self.round_started=True
        report.update(transport='Native RPC over private LAN TCP',tls=False,installer_staged=False,reset_requested=False,
            authentication='PC service challenge-response to mower; separate BLE readback is still required',
            transfer_diagnostics=self.diagnostics)
        try:
            self.handshake();self.auth_in_progress=True
            try:authenticate(self,key,report)
            finally:self.auth_in_progress=False
            self.authenticated=True
            template=accepted.transfer_template()
            selected={'files':dict(self.contents)}
            def bundle(mode):require(mode==self.spec['mode'],'Only the selected package is admitted.');return selected
            template.package=SimpleNamespace(SPECS={self.spec['mode']:None},bundle=bundle,require=require,sha=accepted.package.sha)
            template.upload(self.rpc,dict(self.contents),report,self.begin_cleanup,verify_readback=False)
            require(set(report['retained_files'])==set(self.contents) and self.closed==set(self.contents),
                    'Both selected signed files must be fully written and closed.')
            report['status']='SIGNED_FILES_UPLOADED_INDEPENDENT_BLE_READBACK_PENDING'
        finally:
            if report.get('expected_mower_identity_matched'):
                require(not self.logout_attempted,'Logout cannot be replayed.');self.logout_attempted=True
                self.logging_out=True;self.begin_cleanup()
                try:
                    require(self.identity(4664,15)==(0,b''),'LAN logout was not acknowledged.')
                    require(self.identity(4664,0)==(0,b'\0'),'LAN logout level is unverified.')
                    report['lan_login_after_logout']=0
                finally:self.authenticated=False;self.logging_out=False
