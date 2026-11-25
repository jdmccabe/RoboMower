"""Decode saved retry markers locally. No connection, control or clock inference."""
import argparse
import json
from pathlib import Path
import re

BLOCKERS=('foreign_lease','logger_lease','backend_not_idle','wifi_socket_not_idle','cellular_socket_not_idle',
          'power_not_active','network_not_ready','automatic_fota','wifi_socket_unavailable','tls_on_or_unknown')
ROW=re.compile(r'^(?P<time>[^/]+)/(?P<sequence>[0-9]+)/[A-Z]/RoboMowerNet\.c/1/(?P<values>(?:\^[0-9]+){7})$')

def decode(line):
    if '/RoboMowerNet.c/' not in line:return None
    match=ROW.fullmatch(line)
    if not match:raise ValueError('Malformed retry trace marker')
    cycle,phase,states,flags,leases,mask,external=map(int,match['values'].split('^')[1:])
    if (not 0<cycle<=0xffffffff or cycle%12 or phase not in (0,1) or mask>=1024
        or any(v>0xffffffff for v in (states,flags,leases)) or external not in (0,1,0xffffffff)):
        raise ValueError('Retry trace marker outside declared bounds')
    byte=lambda v,n:(v>>(8*n))&255
    state=dict(zip(('backend','wifi_socket','cellular_socket','power'),[byte(states,n) for n in range(4)]))
    bits=dict(zip(('network_ready','auto_fota','wifi_available','tls'),[byte(flags,n) for n in range(4)]))
    owner=dict(zip(('logger','foreign','pc_target_matches','callback_kind'),[byte(leases,n) for n in range(4)]))
    if (state['wifi_socket']>3 or state['cellular_socket']>3 or owner['logger']+owner['foreign']>3
        or owner['pc_target_matches']>1 or owner['callback_kind']>3
        or any(bits[k]>1 for k in ('network_ready','auto_fota','wifi_available')) or bits['tls'] not in (0,1,255)):
        raise ValueError('Retry trace field outside declared enum')
    return dict(native_time_raw=match['time'],native_sequence=int(match['sequence']),cycle=cycle,
        phase='before_retry' if phase==0 else 'after_retry',states=state,flags=bits,ownership=owner,
        blocker_mask=mask,blocked_by=[name for n,name in enumerate(BLOCKERS) if mask&(1<<n)],
        external_available=None if external==0xffffffff else bool(external),atomic_snapshot=False)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('files',nargs='+',type=Path);a=p.parse_args()
    rows=[]
    for file in a.files:
        if file.stat().st_size>256*1024:raise ValueError('Use bounded decoded native debug files')
        for number,line in enumerate(file.read_text().splitlines(),1):
            item=decode(line)
            if item:rows.append(dict(source_file=file.name,line=number,**item))
    print(json.dumps(dict(status='OFFLINE_RETRY_MARKERS_DECODED',hardware_contacted=False,rows=rows,
        limits='No pairing across files, boot identity or conversion of native time; an absent marker is not proof that a retry did not execute.'),indent=2))

if __name__=='__main__':main()
