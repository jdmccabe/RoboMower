"""Public numeric subset of a terminal firmware-transfer report.

Never carries paths, packet bytes, authentication material or free text. This
report is evidence only; it cannot complete a job or release its ownership.
"""


def uint(value,maximum=0xffffffff):
    return type(value) is int and 0<=value<=maximum


def public_transfer_diagnostics(report):
    raw=report.get('transfer_diagnostics') if isinstance(report,dict) else None
    if not isinstance(raw,dict):return None
    result={}
    storage=raw.get('storage')
    fields=('total','used','blocks','free_blocks','allocated_pages','deleted_pages','retval')
    if (isinstance(storage,dict) and all(uint(storage.get(k)) for k in fields)
            and storage['retval']==0 and storage['total']>0 and storage['used']<=storage['total']
            and storage['free_blocks']<=storage['blocks']):
        result['storage']={k:storage[k] for k in fields}
    limit=raw.get('write_limit')
    if (isinstance(limit,dict) and uint(limit.get('native_bytes'),4096) and limit['native_bytes']>=256
            and type(limit.get('used_bytes')) is int and limit['used_bytes']==min(1800,limit['native_bytes'])):
        result['write_limit']={k:limit[k] for k in ('native_bytes','used_bytes')}
    write=raw.get('last_write')
    if isinstance(write,dict):
        received=write.get('response_received');code=write.get('native_result');size=write.get('reply_bytes')
        returned=write.get('returned_length');ack=write.get('acknowledged')
        response=(uint(code,255) and uint(size,65535) and (uint(returned) if size==4 else returned is None))
        unknown=code is None and size is None and returned is None
        if (uint(write.get('offset'),0x200000) and uint(write.get('requested_bytes'),1800)
                and write['requested_bytes']>0 and type(received) is bool and type(ack) is bool
                and (response if received else unknown)
                and ack==(received and code==0 and size==4 and returned==write['requested_bytes'])):
            result['last_write']={k:write[k] for k in ('offset','requested_bytes','response_received',
                'native_result','reply_bytes','returned_length','acknowledged')}
    return result or None
