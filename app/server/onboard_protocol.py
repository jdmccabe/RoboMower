"""Versioned raw onboard records and request-bound authenticated ACKs. No controls."""
from dataclasses import dataclass
import hashlib
import hmac
import struct
import zlib

RECORD=struct.Struct('<QQ16siiii8hiiHHIBBBBIII')
HEADER=struct.Struct('<4sBBH16s16s32sQQQHHIII')
ACK=struct.Struct('<4sBBH16s16s32sQQ32sII')
MAX_RECORDS=128
MAX_PACKET=HEADER.size+MAX_RECORDS*RECORD.size+32
COUNTERS_UNCERTAIN=1
SCHEMA=hashlib.sha256(b'RMLG1|raw-le96|'+RECORD.format.encode()+b'|frame-independent-of-map-revision|counters-uncertain-bit0|no-cutting-credit').digest()
FIELDS=('sequence','monotonic_ms','frame_id','x_mm','y_mm','z_mm','accuracy_mm','heading_tenths','heading_accuracy_tenths',
        'roll_tenths','pitch_tenths','yaw_tenths','slope_tenths','wheel_right_mm_s','wheel_left_mm_s','wheel_right_counter','wheel_left_counter',
        'blade_rpm','acquisition_span_ms','flags','blade_state','mower_state','activity','reserved_byte','imu_clock_raw','reserved_word','crc32')

class ProtocolError(ValueError):pass
class AuthenticationError(ProtocolError):pass

def require(value,message):
    if not value:raise ProtocolError(message)

def identity(value):return isinstance(value,bytes) and len(value)==16 and any(value)
def crc(raw):return zlib.crc32(raw)&0xffffffff
def tag(key,raw):
    require(isinstance(key,bytes) and len(key)==32,'A provisioned 32-byte device key is required.')
    return hmac.digest(key,raw,'sha256')

def parse_record(raw):
    require(isinstance(raw,bytes) and len(raw)==RECORD.size,'Bad onboard record size.')
    d=dict(zip(FIELDS,RECORD.unpack(raw)))
    require(d['crc32']==crc(raw[:-4]),'Onboard record CRC failed.')
    require(d['reserved_byte']==d['reserved_word']==0 and d['flags']&~0xffff==0,'Unsupported onboard record flags.')
    return d

def encode_record(**fields):
    require(not set(fields)-set(FIELDS),'Unknown onboard field.')
    d={name:fields.get(name,bytes(16) if name=='frame_id' else 0) for name in FIELDS};d['crc32']=0
    raw=RECORD.pack(*(d[k] for k in FIELDS));return raw[:-4]+struct.pack('<I',crc(raw[:-4]))

@dataclass(frozen=True)
class Batch:
    device:bytes
    session:bytes
    first:int
    next_sequence:int
    lost_total:int
    records:tuple[bytes,...]
    digest:bytes
    flags:int

def decode_batch(packet,keys):
    require(isinstance(packet,bytes) and HEADER.size+RECORD.size+32<=len(packet)<=MAX_PACKET,'Bad onboard packet size.')
    magic,version,flags,size,device,session,schema,first,nxt,lost,count,width,body,reserved,checksum=HEADER.unpack_from(packet)
    require(magic==b'RMLG' and version==1 and flags&~COUNTERS_UNCERTAIN==0 and reserved==0 and size==HEADER.size and width==RECORD.size and schema==SCHEMA,'Unsupported onboard protocol/schema.')
    require(identity(device) and identity(session) and 1<=count<=MAX_RECORDS and body==count*RECORD.size and len(packet)==HEADER.size+body+32,'Malformed onboard bounds.')
    require(first+count<=nxt and lost<=nxt and checksum==crc(packet[:HEADER.size-4]),'Invalid sequence bounds or header CRC.')
    key=keys(device)
    if not isinstance(key,bytes) or len(key)!=32 or not hmac.compare_digest(tag(key,packet[:-32]),packet[-32:]):raise AuthenticationError('Onboard authentication failed.')
    rows=tuple(packet[i:i+RECORD.size] for i in range(HEADER.size,len(packet)-32,RECORD.size))
    previous=-1
    for i,row in enumerate(rows):
        r=parse_record(row);require(r['sequence']==first+i and r['monotonic_ms']>=previous,'Onboard record sequence/clock moved backwards.')
        previous=r['monotonic_ms']
    return Batch(device,session,first,nxt,lost,rows,hashlib.sha256(packet).digest(),flags)

def encode_batch(device,session,rows,next_sequence,lost_total,key,*,flags=0):
    rows=tuple(rows);require(1<=len(rows)<=MAX_RECORDS,'Choose 1 to 128 records.')
    parsed=[parse_record(row) for row in rows];first=parsed[0]['sequence']
    header=HEADER.pack(b'RMLG',1,flags,HEADER.size,device,session,SCHEMA,first,next_sequence,lost_total,len(rows),RECORD.size,len(rows)*RECORD.size,0,0)
    header=header[:-4]+struct.pack('<I',crc(header[:-4]));raw=header+b''.join(rows);packet=raw+tag(key,raw)
    decode_batch(packet,lambda d:key if d==device else None)
    return packet

def encode_ack(batch,key):
    end=batch.first+len(batch.records)
    raw=ACK.pack(b'RMAK',1,batch.flags,ACK.size,batch.device,batch.session,SCHEMA,end,batch.lost_total,batch.digest,0,0)
    raw=raw[:-4]+struct.pack('<I',crc(raw[:-4]));return raw+tag(key,raw)

def verify_ack(raw,batch,key):
    require(isinstance(raw,bytes) and len(raw)==ACK.size+32,'Bad onboard ACK size.')
    magic,version,flags,size,device,session,schema,end,lost,digest,reserved,checksum=ACK.unpack(raw[:-32])
    require(hmac.compare_digest(tag(key,raw[:-32]),raw[-32:]),'ACK authentication failed.')
    require((magic,version,flags,size,device,session,schema,end,lost,digest,reserved)==
        (b'RMAK',1,batch.flags,ACK.size,batch.device,batch.session,SCHEMA,batch.first+len(batch.records),batch.lost_total,batch.digest,0)
        and checksum==crc(raw[:ACK.size-4]),'ACK does not match the exact uploaded batch.')
    return end
