"""Bounded segment format and power-loss recovery reference, not mower file I/O.

Native storage must commit bytes durably before RAM records can be retired.
Unsealed files are immutable: recover their valid prefix and start a new file.
"""
from dataclasses import dataclass
import struct
from .onboard_protocol import (
    RECORD, SCHEMA, COUNTERS_UNCERTAIN, MAX_RECORDS, ProtocolError,
    crc, identity, require, parse_record, encode_batch,
)

SEGMENT_HEADER=struct.Struct('<4sBBH16s16s32sHHIQII')
SEGMENT_FOOTER=struct.Struct('<4sBBHIIQQQII')
MAX_SEGMENT_RECORDS=256
MAX_SEGMENT_BYTES=SEGMENT_HEADER.size+MAX_SEGMENT_RECORDS*RECORD.size+SEGMENT_FOOTER.size


@dataclass(frozen=True)
class RecoveredSegment:
    device:bytes
    session:bytes
    number:int
    first:int
    records:tuple[bytes,...]
    next_sequence:int
    lost_total:int
    flags:int
    sealed:bool
    tail_reason:str


def segment_header(device,session,number,first,maximum=MAX_SEGMENT_RECORDS):
    require(identity(device) and identity(session),'Nonzero segment device/session required.')
    require(1<=maximum<=MAX_SEGMENT_RECORDS and 0<=first<2**64 and 0<=number<2**32,'Invalid segment bounds.')
    raw=SEGMENT_HEADER.pack(b'RMSJ',1,0,SEGMENT_HEADER.size,device,session,SCHEMA,RECORD.size,0,number,first,maximum,0)
    return raw[:-4]+struct.pack('<I',crc(raw[:-4]))


def seal_segment(header,records,next_sequence,lost_total):
    """Offline fixture builder. No device files are opened or written."""
    prefix=header+b''.join(records)
    recovered=recover_segment(prefix,SEGMENT_HEADER.unpack(header)[4])
    require(len(recovered.records)==len(records),'Cannot seal an invalid record prefix.')
    require(recovered.first+len(records)<=next_sequence<2**64 and 0<=lost_total<=next_sequence,'Invalid seal counters.')
    last=parse_record(records[-1])['monotonic_ms'] if records else 0
    footer=SEGMENT_FOOTER.pack(b'RMSF',1,0,SEGMENT_FOOTER.size,len(records),0,next_sequence,lost_total,last,crc(prefix),0)
    return prefix+footer[:-4]+struct.pack('<I',crc(footer[:-4]))


def recover_segment(raw,expected_device):
    require(isinstance(raw,bytes) and SEGMENT_HEADER.size<=len(raw)<=MAX_SEGMENT_BYTES,'Invalid segment size.')
    magic,version,flags,size,device,session,schema,width,reserved,number,first,maximum,checksum=SEGMENT_HEADER.unpack_from(raw)
    require((magic,version,flags,size,schema,width,reserved)==(b'RMSJ',1,0,SEGMENT_HEADER.size,SCHEMA,RECORD.size,0)
        and identity(device) and device==expected_device and identity(session)
        and 1<=maximum<=MAX_SEGMENT_RECORDS and checksum==crc(raw[:SEGMENT_HEADER.size-4]),'Invalid segment header.')
    require(len(raw)<=SEGMENT_HEADER.size+maximum*RECORD.size+SEGMENT_FOOTER.size,'Segment exceeds its reserved capacity.')
    offset=SEGMENT_HEADER.size;rows=[];last=-1;reason='unsealed end';sealed=False;nxt=first;lost=0
    while offset<len(raw):
        remaining=len(raw)-offset
        if remaining==SEGMENT_FOOTER.size:
            magic,version,flags,size,count,reserved,nxt_seen,lost_seen,time_seen,body_crc,footer_crc=SEGMENT_FOOTER.unpack_from(raw,offset)
            if ((magic,version,flags,size,count,reserved,time_seen)==(b'RMSF',1,0,SEGMENT_FOOTER.size,len(rows),0,max(0,last))
                and first+len(rows)<=nxt_seen and lost_seen<=nxt_seen
                and body_crc==crc(raw[:offset]) and footer_crc==crc(raw[offset:-4])):
                sealed=True;nxt=nxt_seen;lost=lost_seen;reason='verified seal'
            else:reason='invalid or torn seal'
            break
        if len(rows)==maximum:reason='unsealed tail after capacity';break
        if remaining<RECORD.size:reason='partial record or seal';break
        row=raw[offset:offset+RECORD.size]
        try:fields=parse_record(row)
        except ProtocolError:reason='corrupt record';break
        if fields['sequence']!=first+len(rows) or fields['sequence']==2**64-1 or fields['monotonic_ms']<last:
            reason='record sequence or clock conflict';break
        rows.append(row);last=fields['monotonic_ms'];offset+=RECORD.size
    if not sealed:nxt=first+len(rows)
    return RecoveredSegment(device,session,number,first,tuple(rows),nxt,lost,
        0 if sealed else COUNTERS_UNCERTAIN,sealed,reason)


def upload_packets(segment,key):
    """Complete valid records only; reboot uncertainty remains authenticated."""
    for start in range(0,len(segment.records),MAX_RECORDS):
        yield encode_batch(segment.device,segment.session,segment.records[start:start+MAX_RECORDS],
            segment.next_sequence,segment.lost_total,key,flags=segment.flags)
