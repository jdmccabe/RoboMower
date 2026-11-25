"""Bounded waits for late storage replies; never retransmit a request.

Bind only the existing guarded worker session. Preserve framing, transaction
matching, payload checks, stage90s and all operation/admission checks.
"""
import inspect
import struct
import textwrap

import ble_status
import ram_flash_host as worker

STORAGE={(4826,n) for n in (0,1,2,3,4,11,12,13)}|{(4956,0),(5826,1)}


def deadline(operation):
    if operation in STORAGE:return 60
    if operation in ((4664,10),(4664,11)):return 30
    return 10


def request_deadline(packet):
    operation=struct.unpack_from('<HH',packet,12) if packet[8]==1 and len(packet)>=20 else None
    return deadline(operation)


def bind(parent):
    worker.require(issubclass(parent,worker.WorkerSession),'Existing guarded worker session required')
    exchange=textwrap.dedent(inspect.getsource(ble_status.Session.exchange))
    worker.require(exchange.count('asyncio.timeout(10)')==1,'Exact shared exchange deadline required')
    exchange=exchange.replace('asyncio.timeout(10)','asyncio.timeout(request_deadline(request))')
    namespace=dict(vars(ble_status),request_deadline=request_deadline)
    exec(compile(exchange,str(ble_status.__file__)+'[bounded-storage-wait]','exec'),namespace)
    rpc=textwrap.dedent(inspect.getsource(worker.WorkerSession.rpc))
    anchor='90 if op == (4842, 1) else 10'
    worker.require(rpc.count(anchor)==1,'Exact worker stage/read deadline required')
    rpc=rpc.replace(anchor,'90 if op == (4842, 1) else deadline(op)')
    rpc_namespace=dict(vars(worker),deadline=deadline)
    exec(compile(rpc,str(worker.__file__)+'[bounded-storage-wait]','exec'),rpc_namespace)
    return type('BoundedStorageWaitSession',(parent,),{'exchange':namespace['exchange'],'rpc':rpc_namespace['rpc']})
