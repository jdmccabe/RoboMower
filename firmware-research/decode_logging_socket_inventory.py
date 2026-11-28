"""Decode owner socket snapshots offline, without inferring exclusive ownership."""
import argparse
import json
from pathlib import Path
import re

ROLES=('AMC Wi-Fi','Robotics Wi-Fi','Internal Wi-Fi','AMC cellular',
       'Robotics cellular','Internal cellular','ERIC Wi-Fi','ERIC cellular')
BACKENDS=(0,1,2,0,1,2,3,3)
ROW=re.compile(r'^(?P<time>[^/]+)/(?P<seq>[0-9]+)/[A-Z]/RoboMowerSlots\.c/1/(?P<values>(?:\^[0-9]+){7})$')

def decode(line):
    if '/RoboMowerSlots.c/' not in line:return None
    match=ROW.fullmatch(line)
    if not match:raise ValueError('Malformed socket inventory marker')
    cycle,tag,states,flags,owners,port,raw_state=map(int,match['values'].split('^')[1:])
    slot,phase=tag&255,tag>>8
    if (not 0<cycle<=0xffffffff or not(cycle in (12,24,60) or cycle%120==0)
        or slot>=8 or phase not in (0,1) or any(v>0xffffffff for v in (states,flags,owners))
        or port>0xffffff or raw_state>0xffffffff or owners&0xff>3 or owners>>8&255>3
        or (owners&255)+(owners>>8&255)>3 or owners>>16&255>3 or owners>>24>1):
        raise ValueError('Socket inventory marker outside format bounds')
    b=lambda v,n:(v>>(8*n))&255
    return dict(native_time_raw=match['time'],native_sequence=int(match['seq']),cycle=cycle,
        phase='before_retry' if phase==0 else 'after_retry',socket=slot,role=ROLES[slot],backend=BACKENDS[slot],
        state_reported=b(states,0),state_raw=raw_state,available=b(states,1),tls_reported=b(states,2),certificate_validation=b(states,3),
        backend_state=b(flags,0),power=b(flags,1),network_ready=b(flags,2),external_available=b(flags,3),
        logger_leases=b(owners,0),foreign_leases=b(owners,1),callback_kind=b(owners,2),
        pc_target_matches=b(owners,3),port_id=port&65535,tls_requested=(port>>16)&255,atomic_snapshot=False,
        independently_usable_for_logging=None)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('files',nargs='+',type=Path);a=p.parse_args()
    rows=[]
    for file in a.files:
        if file.stat().st_size>256*1024:raise ValueError('Bounded decoded debug file required')
        for number,line in enumerate(file.read_text().splitlines(),1):
            row=decode(line)
            if row:rows.append(dict(source_file=file.name,line=number,**row))
    print(json.dumps(dict(status='SOCKET_INVENTORY_DECODED_OFFLINE',rows=rows,hardware_contacted=False,
        limits='No boot pairing, wall-clock qualification or claim that an idle role is free for our use.'),indent=2))
