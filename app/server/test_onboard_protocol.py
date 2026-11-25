import hashlib
import hmac
import struct
import unittest
from .onboard_protocol import *

KEY=bytes(range(32));DEVICE=bytes(range(1,17));SESSION=bytes(range(17,33))

def packet(first=0,count=3,session=SESSION):
    rows=[encode_record(sequence=first+i,monotonic_ms=(first+i)*200,roll_tenths=-123,wheel_right_mm_s=-200,blade_rpm=0) for i in range(count)]
    return encode_batch(DEVICE,session,rows,first+count,first,KEY)

class OnboardProtocolTests(unittest.TestCase):
    def test_records_preserve_raw_units_and_ack_is_bound_to_packet_and_session(self):
        self.assertEqual(RECORD.size,96);self.assertEqual(HEADER.size,112);self.assertEqual(ACK.size,128)
        raw=packet();batch=decode_batch(raw,lambda d:KEY);r=parse_record(batch.records[0])
        self.assertEqual(r['roll_tenths'],-123);self.assertEqual(r['wheel_right_mm_s'],-200);self.assertEqual(r['blade_rpm'],0)
        ack=encode_ack(batch,KEY);self.assertEqual(verify_ack(ack,batch,KEY),3)
        with self.assertRaises(ProtocolError):verify_ack(ack,decode_batch(packet(1),lambda d:KEY),KEY)
        with self.assertRaises(ProtocolError):verify_ack(ack,decode_batch(packet(session=bytes(range(33,49))),lambda d:KEY),KEY)

    def test_wrong_key_tampering_and_incomplete_packets_are_refused(self):
        raw=packet()
        with self.assertRaises(AuthenticationError):decode_batch(raw,lambda d:bytes(32))
        for i in (0,50,HEADER.size+30,len(raw)-1):
            changed=bytearray(raw);changed[i]^=1
            with self.assertRaises(ProtocolError):decode_batch(bytes(changed),lambda d:KEY)
        for changed in (b'',raw[:-1],raw+b'x'):
            with self.assertRaises(ProtocolError):decode_batch(changed,lambda d:KEY)

    def test_record_crc_reserved_fields_and_backward_clocks_fail_even_with_valid_hmac(self):
        raw=bytearray(packet());raw[HEADER.size+30]^=1;raw[-32:]=tag(KEY,raw[:-32])
        with self.assertRaisesRegex(ProtocolError,'CRC'):decode_batch(bytes(raw),lambda d:KEY)
        for field in ('reserved_byte','reserved_word','flags'):
            row=encode_record(**{field:0x80000000 if field!='reserved_byte' else 1})
            with self.assertRaises(ProtocolError):parse_record(row)
        rows=[encode_record(sequence=0,monotonic_ms=200),encode_record(sequence=1,monotonic_ms=0)]
        with self.assertRaises(ProtocolError):encode_batch(DEVICE,SESSION,rows,2,0,KEY)

if __name__=='__main__':unittest.main()
