"""Exact cached/new owner packages; no overwrite, credentials or firmware API.

Retained files must match every byte through EOF before any new file is created.
The established capacity, create-only, close, request and failure gates remain.
"""
import struct
from owner_package_transfer import FixedPackageFiles,require,opened,transfer as original_transfer

class CachedPackageFiles(FixedPackageFiles):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.cached=set();self.last_capacity=None;self.last_result=None;self.failure_reason=None
    def begin(self,op,data):
        if op==(4826,2) and data.startswith(b'\0\1\0\0\0'):
            name=self.path(data,b'\0\1\0\0\0')
            if name in self.cached:
                require(not self.failed and self.pending is None,'Transfer failed or request pending.')
                self.calls+=1;require(self.calls<=20000,'Owner package request budget exceeded.')
                self.pending=(op,data,(name,'read'));return
        return super().begin(op,data)
    def complete(self,code,body):
        require(self.pending is not None,'Pending package operation required.')
        op,data,details=self.pending
        self.last_result=dict(operation=list(op),result=code,reply_bytes=len(body))
        if op==(4956,0) and code==0 and len(body)==28:
            self.last_capacity=dict(zip(('total','used','blocks','free_blocks','allocated_pages','deleted_pages','result'),struct.unpack('<6Ii',body)))
        try:
            if op==(4826,13) and code==0:
                name,_=self.listings[data]
                require(len(body)==17+len(name)+1 and body[17:]==name.encode()+b'\0','Cached listing path or width differs.')
                size,crc,kind,created,modified=struct.unpack_from('<IIBII',body)
                require(kind==0 and size==len(self.files[name]),'Cached file type or size differs; preserve it.')
                self.cached.add(name);self.pending=None;return code,body
            return super().complete(code,body)
        except Exception as error:
            self.failure_reason=str(error);raise
    def report(self):
        return dict(super().report(),cached=sorted(self.cached),cached_verified=sorted(self.cached&self.verified),
                    last_capacity=self.last_capacity,last_result=self.last_result,failure_reason=self.failure_reason)

async def transfer(gate,rpc,persist=lambda:None):
    if gate.verify_only:return await original_transfer(gate,rpc,persist)
    for op,data in [((4826,0),b''),((4826,1),b''),((4956,0),b'\0'),((4826,26),b'')]:
        await gate.call(rpc,op,data)
    for name in gate.files:
        async with opened(gate,rpc,(4826,11),b'\0'+name.encode()+b'\0',(4826,12)) as listing:
            await gate.call(rpc,(4826,13),listing)
    async def verify(name):
        raw=gate.files[name]
        async with opened(gate,rpc,(4826,2),b'\0\1\0\0\0'+name.encode()+b'\0',(4826,3)) as handle:
            while gate.read_bytes[name]<len(raw):
                count=min(gate.maximum,len(raw)-gate.read_bytes[name])
                await gate.call(rpc,(4826,4),handle+struct.pack('<I',count))
                if gate.calls%32==0:persist()
            await gate.call(rpc,(4826,4),handle+struct.pack('<I',1))
        persist()
    # Verify every retained file before creating even the first absent file.
    for name in gate.files:
        if name in gate.cached:await verify(name)
    for name,raw in gate.files.items():
        if name in gate.cached:continue
        async with opened(gate,rpc,(4826,2),b'\0\0\1\1\1'+name.encode()+b'\0',(4826,3)) as handle:
            for offset in range(0,len(raw),gate.maximum):
                part=raw[offset:offset+gate.maximum]
                await gate.call(rpc,(4826,5),handle+struct.pack('<I',len(part))+part)
                if gate.calls%32==0:persist()
        await verify(name)
    require(gate.verified==set(gate.files) and not gate.handles and not gate.listings,'Both exact signed pairs must be verified and closed.')
    return gate.report()
