"""Exact archived Main authentication/FOTA call evidence, using isolated RAM.

No Bluetooth, network, PIN input, image patching or hardware execution. The
parameter/list routines and backend state dispatcher are stubbed; this does not
qualify their RTOS behavior or establish a connection. Historical helpers stay sealed.
"""
import argparse
import json
from pathlib import Path
import struct

from inspect_bindings import (BASE,ROOT,IMAGE_SHA,MODEL_SHA,NativeFixture,load,digest,
    STACK,RETURN,UC_HOOK_CODE,UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3,
    UC_ARM_REG_LR,UC_ARM_REG_PC,Cs,CS_ARCH_ARM,CS_MODE_THUMB)

ROLE_SETTER=0x080326f4
ROLE_END=0x0803276a
REQUEST=0x08103fa8
AVAILABLE=0x0810434c
ENABLED=0x08104364
CONTEXT=0x20012000
PORT=0x12340001
MODULE=0x258
READ=0x08037fb0
WRITE=0x08037fcc
BACKEND_REQUEST=0x0806f044
STUBS={0x0803600a,0x08035ee8,0x0803fa7c,0x08035fa4,READ,WRITE,BACKEND_REQUEST}
BACKEND_TABLE=0xc0000000
BACKEND_STRIDE=0x18c
BACKEND_CONFIG=BACKEND_TABLE+0x1000
CLAIM_CLIENT=0x080718e0
DISPATCH_BACKEND=0x08070718


class Fixture(NativeFixture):
    def __init__(self,image,mode,initial_role=0,available=1,enabled=1,write_return=1,notify_return=1):
        self.mode=mode;self.available=available;self.enabled=enabled
        self.write_return=write_return;self.notify_return=notify_return
        self.calls=[];self.state_writes=[]
        self.role_list=struct.unpack_from('<I',image,0x08032bac-BASE)[0]
        self.warn=struct.unpack_from('<I',image,0x08104a5c-BASE)[0]
        assert 0x20000000<=self.warn<0x20050000
        super().__init__(image)
        self.cpu.mem_write(CONTEXT,b'\xa5'*12+bytes([initial_role,1])+b'\xa5'*18)
        self.cpu.hook_add(UC_HOOK_CODE,self.route)

    def write(self,c,access,address,size,value,data):
        if self.mode=='role' and CONTEXT+12<=address and address+size<=CONTEXT+14:
            self.state_writes.append({'offset':address-CONTEXT,'bytes':size,'value':value});return
        if self.mode=='fota' and address==self.warn and size==1:
            self.state_writes.append({'enabled_read_warning':value});return
        super().write(c,access,address,size,value,data)

    def route(self,c,address,size,data):
        regs=[c.reg_read(reg) for reg in (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3)]
        if address in STUBS:
            event={'address':hex(address)};result=1
            if self.mode=='role':
                if address==0x0803600a:
                    assert regs[1]==self.role_list;result=0
                elif address==0x08035ee8:
                    assert regs[:2]==[self.role_list,PORT];result=CONTEXT
                else:assert address in (0x0803fa7c,0x08035fa4)
            elif address==READ:
                assert regs[0]==MODULE and regs[1] in (0,1) and regs[2]==1
                assert STACK-1024<=regs[3]<STACK
                value=self.available if regs[1]==0 else self.enabled
                event.update(kind='parameter_read',key=regs[1],mock_value=value)
                result=int(value is not None)
                if result:c.mem_write(regs[3],bytes([value]))
            elif address==WRITE:
                assert regs[:3]==[MODULE,4,4] and STACK-1024<=regs[3]<=STACK-4
                assert bytes(c.mem_read(regs[3],4))==bytes(4)
                event.update(kind='parameter_write',key=4,value=0,mock_return=self.write_return);result=self.write_return
            elif address==BACKEND_REQUEST:
                assert regs[:2]==[1,MODULE]
                event.update(kind='backend_request',backend=1,client=MODULE,mock_return=self.notify_return);result=self.notify_return
            else:assert address==0x0803fa7c;event['kind']='logging'
            self.calls.append(event)
            c.reg_write(UC_ARM_REG_R0,result);c.reg_write(UC_ARM_REG_PC,c.reg_read(UC_ARM_REG_LR));return
        allowed=(ROLE_SETTER<=address<ROLE_END) if self.mode=='role' else (
            REQUEST<=address<0x08103fda or AVAILABLE<=address<0x081043a0)
        assert allowed or address==RETURN,'Unexpected native execution: '+hex(address)


class BackendFixture(NativeFixture):
    """Run native client admission, stopping at the backend state dispatcher.

    This is synthetic SDRAM, not a snapshot of a live backend or its clients.
    """
    def __init__(self,image,clients,socket_count=1):
        self.slot=BACKEND_TABLE+BACKEND_STRIDE+4
        self.calls=[];self.state_writes=[]
        assert struct.unpack_from('<I',image,0x0806fab8-BASE)[0]==BACKEND_TABLE
        super().__init__(image)
        self.cpu.mem_map(BACKEND_TABLE,0x2000)
        self.cpu.mem_write(self.slot,b'\xa5'*BACKEND_STRIDE)
        self.cpu.mem_write(self.slot,struct.pack('<I',BACKEND_CONFIG))
        self.cpu.mem_write(BACKEND_CONFIG+6,bytes([socket_count]))
        self.cpu.mem_write(self.slot+0x18,struct.pack('<4I',*clients,0xa5a5a5a5))
        self.before=bytes(self.cpu.mem_read(self.slot,BACKEND_STRIDE))
        self.cpu.hook_add(UC_HOOK_CODE,self.route)

    def write(self,c,access,address,size,value,data):
        if self.slot+0x18<=address and address+size<=self.slot+0x28:
            self.state_writes.append({'offset':address-self.slot,'bytes':size,'value':value});return
        super().write(c,access,address,size,value,data)

    def route(self,c,address,size,data):
        if address in (DISPATCH_BACKEND,0x0803fa7c):
            regs=[c.reg_read(reg) for reg in (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2)]
            if address==DISPATCH_BACKEND:
                assert regs==[self.slot,1,0]
                self.calls.append({'kind':'backend_state_dispatch','slot':hex(self.slot),'event':1,'argument':0})
            else:self.calls.append({'kind':'logging'})
            c.reg_write(UC_ARM_REG_R0,0)
            c.reg_write(UC_ARM_REG_PC,c.reg_read(UC_ARM_REG_LR));return
        assert BACKEND_REQUEST<=address<0x0806f0a6 or CLAIM_CLIENT<=address<0x08071922 or address==RETURN,hex(address)

    def result(self,backend,client=MODULE):
        result=self.call(BACKEND_REQUEST,backend,client)
        after=bytes(self.cpu.mem_read(self.slot,BACKEND_STRIDE))
        assert after[:0x18]==self.before[:0x18] and after[0x28:]==self.before[0x28:]
        return {'entry_return':result,'clients':list(struct.unpack_from('<3I',after,0x18)),
            'counter':struct.unpack_from('<I',after,0x24)[0],'calls':self.calls,'state_writes':self.state_writes}


def inspect():
    image,model=load()
    methods={row['family']+'.'+row['command']:row for row in model['methods']}
    levels=next(row['enums'] for row in model['types'] if row['name']=='tIAuthentication_LoginLevel')
    assert {int(row['value']):row['key'] for row in levels}[5]=='IAUTHENTICATION_LEVEL_INTERNAL_LINK'
    backends=next(row['enums'] for row in model['types'] if row['name']=='tIBackend_Backend')
    assert {int(row['value']):row['key'] for row in backends}[1]=='IBACKEND_ROBOTICS'
    # Tie the examined entry to the exact dispatch record, rather than merely
    # guessing a native function from a neighboring disassembly window.
    record=struct.unpack_from('<HHI',image,0x08020de8-BASE)
    assert record==(5296,8,0x08180e3b)
    assert image[0x08180e40-BASE:0x08180e44-BASE]==bytes.fromhex('83f7b2f8')
    assert struct.unpack_from('<HHI',image,0x08023ee4-BASE)==(5090,0,0x08195189)
    branch,=Cs(CS_ARCH_ARM,CS_MODE_THUMB).disasm(image[0x081951a6-BASE:0x081951aa-BASE],0x081951a6)
    assert branch.mnemonic=='bl' and branch.op_str=='#'+hex(BACKEND_REQUEST)
    assert methods['Backend.Connect']['loginLevels']==['IAUTHENTICATION_LEVEL_ADVANCED']
    roles=[]
    for initial in range(6):
        fixture=Fixture(image,'role',initial_role=initial)
        result=fixture.call(ROLE_SETTER,PORT,1);state=bytes(fixture.cpu.mem_read(CONTEXT,32))
        assert result==1 and state[12:14]==b'\1\0' and state[:12]==b'\xa5'*12 and state[14:]==b'\xa5'*18
        roles.append({'initial_role':initial,'requested_role':1,'final_role':state[12],
            'return_value':result,'state_writes':fixture.state_writes})
    scenarios=(('available_read_zero',None,1,1,1,0),('unavailable',0,1,1,1,0),
        ('disabled',1,0,1,1,0),('both_enabled',1,1,1,1,1),
        ('enabled_read_zero_fallback',1,None,1,1,1),('write_return_zero',1,1,0,1,1),
        ('notification_return_zero',1,1,1,0,1))
    requests=[]
    for name,available,enabled,written,notified,expected in scenarios:
        fixture=Fixture(image,'fota',available=available,enabled=enabled,write_return=written,notify_return=notified)
        result=fixture.call(REQUEST)
        assert result==expected
        mutations=[call for call in fixture.calls if call.get('kind') in ('parameter_write','backend_request')]
        assert len(mutations)==2*expected
        requests.append({'case':name,'entry_return':result,'calls':fixture.calls,'native_state_writes':fixture.state_writes})
    backend_cases=(
        ('invalid_backend',4,(0,0,0),1,0,(0,0,0)),
        ('no_configured_sockets',1,(0,0,0),0,0,(0,0,0)),
        ('first_free_client',1,(0,0,0),1,1,(MODULE,0,0)),
        ('second_free_client',1,(7,0,0),1,1,(7,MODULE,0)),
        ('third_free_client',1,(7,8,0),1,1,(7,8,MODULE)),
        ('already_registered',1,(MODULE,7,8),1,1,(MODULE,7,8)),
        ('client_slots_full',1,(7,8,9),1,0,(7,8,9)),
    )
    backends=[]
    for name,backend,clients,socket_count,expected,final_clients in backend_cases:
        fixture=BackendFixture(image,clients,socket_count)
        result=fixture.result(backend)
        assert result['entry_return']==expected and result['clients']==list(final_clients)
        dispatched=[call for call in result['calls'] if call['kind']=='backend_state_dispatch']
        assert len(dispatched)==expected and result['counter']==(0 if expected else 0xa5a5a5a5)
        if not expected:assert not result['state_writes']
        backends.append({'case':name,'backend':backend,'client':MODULE,'configured_socket_count':socket_count,
            'initial_clients':list(clients),**result})
    return {'status':'ARCHIVED_MAIN_STOCK_REQUEST_ABI_OBSERVED_IN_ISOLATED_FIXTURES','main_sha256':IMAGE_SHA,'metadata_sha256':MODEL_SHA,
        'source_sha256':digest(Path(__file__).read_bytes()),'role_setter':hex(ROLE_SETTER),'request_entry':hex(REQUEST),
        'operator_role_replacement':roles,'request_scenarios':requests,
        'backend_request_entry':hex(BACKEND_REQUEST),'backend_client_cases':backends,
        'rpc_login_levels':methods['Fota.CheckForUpdate']['loginLevels'],
        'backend_rpc_login_levels':methods['Backend.Connect']['loginLevels'],
        'scope':'Exact native entries and backend client admission, synthetic RAM/SDRAM and stubbed list/parameter/logging/state-dispatch callees; no device or complete RTOS.',
        'limits':['The native entry has no PIN argument; public RPC access still requires Operator/Advanced.',
            'Native fallback after an enabled-read zero and ignored mocked write/backend returns require extra gates and observed completion.',
            'Native backend client admission is exercised; its state-machine dispatcher is stubbed and does not qualify task context or connection completion.',
            'No network connection, mowing behavior, file transfer, Main-owned proxy, firmware adapter or unattended upload is qualified.',
            'Main role behavior does not prove the unavailable WifiBle executable has the same implementation.']}


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',type=Path)
    args=parser.parse_args();result=inspect()
    if args.output:
        path=args.output.resolve();private=(ROOT.parent/'private').resolve()
        if not path.is_relative_to(private):raise ValueError('Private offline result required.')
        path.parent.mkdir(parents=True,exist_ok=True)
        with path.open('x',encoding='utf-8') as stream:json.dump(result,stream,indent=2);stream.write('\n')
    print(json.dumps({'status':result['status'],'role_cases':len(result['operator_role_replacement']),
        'request_cases':len(result['request_scenarios']),'backend_cases':len(result['backend_client_cases']),
        'hardware_contacted':False}))


if __name__=='__main__':main()
