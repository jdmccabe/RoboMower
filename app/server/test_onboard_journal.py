import unittest
from .onboard_journal import *
from .onboard_protocol import decode_batch,encode_record,encode_ack,verify_ack,tag,HEADER
from .test_onboard_protocol import DEVICE,SESSION,KEY


class OnboardJournalTests(unittest.TestCase):
    def fixture(self,count=8):
        header=segment_header(DEVICE,SESSION,7,10,maximum=max(8,count))
        rows=[encode_record(sequence=10+i,monotonic_ms=i*200,x_mm=-i) for i in range(count)]
        return header,rows,seal_segment(header,rows,10+count+2,4)

    def test_every_truncation_recovers_only_complete_prefix_and_marks_uncertain_counters(self):
        header,rows,complete=self.fixture()
        for end in range(len(complete)+1):
            raw=complete[:end]
            if end<len(header):
                with self.assertRaises(ProtocolError):recover_segment(raw,DEVICE)
                continue
            result=recover_segment(raw,DEVICE)
            count=min(len(rows),(end-len(header))//RECORD.size)
            self.assertEqual(result.records,tuple(rows[:count]),end)
            self.assertEqual(result.sealed,end==len(complete),end)
            if not result.sealed:
                self.assertEqual(result.next_sequence,10+count,end)
                self.assertEqual(result.flags,COUNTERS_UNCERTAIN,end)
            else:self.assertEqual((result.next_sequence,result.lost_total),(20,4))

    def test_corruption_never_skips_forward_to_apparently_good_tail(self):
        header,rows,raw=self.fixture()
        bad=bytearray(raw);bad[len(header)+3*RECORD.size+33]^=1
        result=recover_segment(bytes(bad),DEVICE)
        self.assertEqual(result.records,tuple(rows[:3]));self.assertFalse(result.sealed)
        bad=bytearray(raw);bad[-1]^=1
        result=recover_segment(bytes(bad),DEVICE)
        self.assertEqual(result.records,tuple(rows));self.assertEqual(result.tail_reason,'invalid or torn seal')
        for offset in (0,40,60,len(header)-1):
            bad=bytearray(raw);bad[offset]^=1
            with self.assertRaises(ProtocolError):recover_segment(bytes(bad),DEVICE)
        with self.assertRaises(ProtocolError):recover_segment(raw,bytes(range(33,49)))

    def test_recovered_uncertainty_is_signed_and_ack_cannot_be_reused_for_clean_source(self):
        header,rows,raw=self.fixture()
        recovered=recover_segment(raw[:-48],DEVICE)
        packet=next(upload_packets(recovered,KEY));batch=decode_batch(packet,lambda d:KEY)
        self.assertEqual(batch.flags,COUNTERS_UNCERTAIN)
        self.assertEqual(verify_ack(encode_ack(batch,KEY),batch,KEY),18)
        clean=decode_batch(next(upload_packets(recover_segment(raw,DEVICE),KEY)),lambda d:KEY)
        with self.assertRaises(ProtocolError):verify_ack(encode_ack(batch,KEY),clean,KEY)
        changed=bytearray(packet);changed[5]=2
        changed[HEADER.size-4:HEADER.size]=struct.pack('<I',crc(changed[:HEADER.size-4]))
        changed[-32:]=tag(KEY,changed[:-32])
        with self.assertRaises(ProtocolError):decode_batch(bytes(changed),lambda d:KEY)

    def test_maximum_segment_is_bounded_and_uploads_in_two_chunks(self):
        header,rows,raw=self.fixture(256)
        result=recover_segment(raw,DEVICE);self.assertTrue(result.sealed)
        packets=list(upload_packets(result,KEY));self.assertEqual(len(packets),2)
        self.assertEqual([len(decode_batch(p,lambda d:KEY).records) for p in packets],[128,128])
        with self.assertRaises(ProtocolError):recover_segment(raw+b'x',DEVICE)
        with self.assertRaises(ProtocolError):segment_header(DEVICE,SESSION,0,0,257)


if __name__=='__main__':unittest.main()
