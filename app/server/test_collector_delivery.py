"""Offline end-to-end delivery; native file bytes and durable acknowledgements."""
from contextlib import contextmanager
import gzip
from http.client import HTTPConnection
from pathlib import Path
import struct
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import cbor2

from .collector_decode import VERSION, decode
from .collector_protocol import CHANNEL, MEDIA_TYPE, PROFILE_SHA256, decode_file, encode_file, verify_ack
from .collector_store import CollectorProfile, CollectorStore
from .onboard_protocol import AuthenticationError, ProtocolError
from .onboard_receiver import server
from .onboard_store import DeviceProfile, OnboardConflict, OnboardFull, OnboardStore


DEVICE, KEY, SERIAL, MID = bytes(range(1,17)), bytes(range(32,64)), 123456, 'synthetic-mower'


def native_file(cycles=range(12), *, boot=42, reset=10000, missing=False, offset=0):
    records = []
    for cycle in cycles:
        values = {
            5242<<16|5: struct.pack('<iiihiih',100+cycle,200,0,900,15,25,8),
            5242<<16|11: struct.pack('<ii',-1000000000,450000000),
            5242<<16|8: b'\1', 5242<<16|9: b'\1', 5844<<16|1: b'\1',
            4958<<16|5: struct.pack('<hhh',-10+offset,25,900),
            4958<<16|2: struct.pack('<h',27), 4958<<16|4: b'\1',
            5000<<16|26: struct.pack('<h',-123),
            4586<<16|2: b'\6', 4586<<16|3: b'\3', 4586<<16|6: bytes(4),
        }
        if missing:
            del values[4958<<16|5]
        filtered = {5318<<16|7:{0:struct.pack('<BH',0,2300)}, 5318<<16|12:{0:b'\0\2'},
                    4804<<16|3:{3228150592:struct.pack('<IIII',boot,reset,cycle,3)}}
        records.append(dict(st=100000+cycle*5,ms=1000+cycle*5000,rsp=[dict(ni=0,a=dict(s=values,fl=filtered))]))
    return gzip.compress(cbor2.dumps(dict(swPkgVersion='synthetic',cfgPkgVersion='synthetic',
        nodes=[dict(ni=0,name='Main',type=40,swVersionString=VERSION)],recordings=records)),mtime=0)


class CollectorDeliveryTests(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).resolve().parents[1]/'private/test-workspaces'
        root.mkdir(parents=True,exist_ok=True)
        folder = tempfile.TemporaryDirectory(dir=root)
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)/'received.sqlite3'
        self.store = CollectorStore(self.path)
        self.profiles = {DEVICE:CollectorProfile(MID,SERIAL,KEY)}

    def packet(self, number=0, cycles=range(12), **kwargs):
        return encode_file(DEVICE,SERIAL,number,native_file(cycles,**kwargs),KEY)

    def test_native_filtered_blade_units_missing_readings_and_clock_gaps(self):
        data = decode(native_file([0,1,4],missing=True))
        self.assertIsNone(data['samples'][0]['roll_deg'])
        self.assertEqual(data['samples'][0]['readings']['motion']['speed_mm_s'],-123)
        self.assertEqual(data['samples'][0]['readings']['blade']['measured_rpm'],2300)
        self.assertEqual(data['samples'][0]['boot_identity'],[42,10000])
        self.assertEqual(data['counter_or_clock_breaks'],[dict(record=2,kind='collector_cycle_gap_or_repeat'),
                                                      dict(record=2,kind='native_clock_gap_or_reset')])
        self.assertFalse(data['terrain_qualified']);self.assertFalse(data['cutting_credit'])

    def test_source_clock_anchor_survives_reopen_and_rejects_stale_or_foreign_tail(self):
        packet=self.packet();self.store.accept(packet,self.profiles)
        reading=dict(started_utc_ms=1700000000000,finished_utc_ms=1700000000010,local_seconds=100060)
        self.assertTrue(self.store.record_clock(packet,self.profiles,reading,[193,0]))
        anchors=CollectorStore(self.path).clock_anchors(MID,SERIAL)
        self.assertEqual(len(anchors),1);self.assertEqual(anchors[0]['cycle'],11)
        self.assertEqual(anchors[0]['cutter_offset'],[193,0])
        dated,undated=self.store.last_cut_samples(MID,SERIAL)
        self.assertEqual((len(dated),undated),(12,0))
        self.assertEqual(self.store.last_cut_samples('another-mower',SERIAL),([],0))
        self.assertEqual(anchors[0]['offset_lower_ms'],1700000000000-100060000-999)
        self.store.record_clock(packet,self.profiles,reading,[193,0])
        self.assertEqual(self.store.clock_anchors(MID,SERIAL),anchors)
        self.assertEqual(self.store.clock_anchors('another-mower',SERIAL),[])
        self.assertFalse(self.store.record_clock(packet,self.profiles,dict(reading,local_seconds=101000),[193,0]))
        with self.assertRaises(AuthenticationError):
            self.store.record_clock(packet,{DEVICE:CollectorProfile(MID,SERIAL+1,KEY)},reading,[193,0])

    def test_authenticated_packets_and_ack_bind_every_file_identity_field(self):
        raw = self.packet()
        parsed = decode_file(raw,lambda device:KEY)
        ack,result = self.store.accept(raw,self.profiles)
        self.assertEqual(result,dict(new_files=1,new_samples=12,duplicate_files=0))
        self.assertTrue(verify_ack(ack,parsed,KEY))
        for alternate in (self.packet(1), self.packet(cycles=range(12,24))):
            with self.assertRaises(AuthenticationError):verify_ack(ack,decode_file(alternate,lambda device:KEY),KEY)
        for location in (8,len(raw)//2,len(raw)-1):
            changed=bytearray(raw);changed[location]^=1
            with self.assertRaises(ProtocolError):self.store.accept(bytes(changed),self.profiles)
        with self.assertRaises(AuthenticationError):self.store.accept(raw,{DEVICE:CollectorProfile(MID,SERIAL+1,KEY)})
        with self.assertRaises(AuthenticationError):self.store.accept(raw,{DEVICE:CollectorProfile(MID,SERIAL,KEY,bytes(32))})

    def test_lost_ack_duplicate_alias_and_store_reopen_preserve_one_import(self):
        packet=self.packet()
        first=self.store.accept(packet,self.profiles)[0]
        original=self.store.saved_logs(MID,SERIAL)
        reopened=CollectorStore(self.path)
        ack,result=reopened.accept(packet,self.profiles)
        self.assertEqual(first,ack);self.assertEqual(result['new_files'],0)
        self.assertEqual(reopened.saved_logs(MID,SERIAL),original)
        self.assertEqual(reopened.accept(self.packet(999),self.profiles)[1]['new_samples'],0)
        self.assertIsNone(reopened.saved_logs('another-mower',SERIAL)['file'])
        self.assertIsNone(reopened.saved_logs(MID,SERIAL+1)['file'])

    def test_conflicting_source_cycle_and_quota_failure_roll_back_entire_file(self):
        self.store.accept(self.packet(),self.profiles)
        with self.assertRaises(OnboardConflict):self.store.accept(self.packet(1,offset=1),self.profiles)
        full=CollectorStore(self.path,max_samples=13)
        with self.assertRaises(OnboardFull):full.accept(self.packet(2,range(12,24)),self.profiles)
        self.assertEqual(self.store.boot_window(MID,SERIAL)[0][0]['samples'],12)
        self.assertEqual(len(self.store.saved_logs(MID,SERIAL)['files']),1)

    def test_quota_counters_survive_reopen_duplicate_and_rollback(self):
        first=self.packet()
        self.store.accept(first,self.profiles)
        with self.store.connect() as db:
            size=db.execute('SELECT SUM(length(raw)+length(payload)) FROM collector_files').fetchone()[0]
            size+=db.execute('SELECT SUM(length(payload)) FROM collector_samples').fetchone()[0]
        full=CollectorStore(self.path,max_bytes=size)
        self.assertEqual(full.capacity_percent(),100)
        full.accept(first,self.profiles)
        second=self.packet(1,range(12,24))
        with self.assertRaises(OnboardFull):full.accept(second,self.profiles)
        with full.connect() as db:
            self.assertEqual(db.execute('SELECT files,samples,bytes FROM collector_usage').fetchone(),(1,12,size))
        self.store.accept(second,self.profiles)
        self.assertEqual(CollectorStore(self.path,max_files=4).capacity_percent(),50)

    def test_precommit_failure_has_no_ack_and_retry_can_import_all_samples(self):
        original=self.store.connect
        @contextmanager
        def failing():
            with original() as db:
                yield db
                raise OSError('synthetic commit failure')
        with patch.object(self.store,'connect',failing):
            with self.assertRaises(OSError):self.store.accept(self.packet(),self.profiles)
        self.assertEqual(self.store.saved_logs(MID,SERIAL)['files'],[])
        self.assertEqual(self.store.accept(self.packet(),self.profiles)[1]['new_samples'],12)

    def test_bad_gzip_trailing_members_cbor_duplicates_and_foreign_node_rejected(self):
        valid=native_file()
        for raw in (valid[:-1],valid+valid,gzip.compress(b'\xa2\x61x\x01\x61x\x02'),gzip.compress(b'\x80')):
            with self.assertRaises(ValueError):decode(raw)
        doc=cbor2.loads(gzip.decompress(valid));doc['nodes'][0]['swVersionString']='other'
        with self.assertRaises(ValueError):decode(gzip.compress(cbor2.dumps(doc)))

    def test_native_transport_adds_no_encryption_and_rejects_wrong_mac_after_listener_restart(self):
        profiles={DEVICE:DeviceProfile(MID,KEY)}
        packet=self.packet(); parsed=decode_file(packet,lambda device:KEY)
        def host():
            return server('127.0.0.1',0,OnboardStore(self.path),profiles,
                          collector_store=CollectorStore(self.path),collector_profiles=self.profiles,native_cleartext=True)
        for run in range(2):
            listener=host();worker=threading.Thread(target=listener.serve_forever,daemon=True);worker.start()
            try:
                connection=HTTPConnection('127.0.0.1',listener.server_port,timeout=3)
                connection.request('POST','/upload/native-v1',packet,{'Content-Type':MEDIA_TYPE})
                response=connection.getresponse();self.assertEqual(response.status,200)
                self.assertEqual(connection.sock,None)  # HTTP/1.0 closes after this response.
                if run: self.assertTrue(verify_ack(response.read(),parsed,KEY))
                else: response.close()  # Deliberately discard the committed ACK.
                connection.close()
                wrong=HTTPConnection('127.0.0.1',listener.server_port,timeout=3)
                try:
                    changed=packet[:-1]+bytes([packet[-1]^1])
                    wrong.request('POST','/upload/native-v1',changed,{'Content-Type':MEDIA_TYPE})
                    rejected=wrong.getresponse();self.assertEqual(rejected.status,401);rejected.read()
                finally:wrong.close()
            finally:listener.shutdown();listener.server_close();worker.join(3)
        self.assertEqual(CollectorStore(self.path,readonly=True).boot_window(MID,SERIAL)[0][0]['samples'],12)

    def test_native_http_accepts_maintenance_sized_gaps_between_body_bursts(self):
        packet=self.packet()
        listener=server('127.0.0.1',0,OnboardStore(self.path),{DEVICE:DeviceProfile(MID,KEY)},
            collector_store=self.store,collector_profiles=self.profiles,native_cleartext=True)
        worker=threading.Thread(target=listener.serve_forever,daemon=True);worker.start()
        connection=HTTPConnection('127.0.0.1',listener.server_port,timeout=20)
        try:
            connection.putrequest('POST','/upload/native-v1')
            connection.putheader('Content-Type',MEDIA_TYPE);connection.putheader('Content-Length',len(packet))
            connection.endheaders();connection.send(packet[:20])
            time.sleep(5.1)  # Real wall time, longer than the old three-second idle limit.
            connection.send(packet[20:])
            response=connection.getresponse();self.assertEqual(response.status,200)
            self.assertTrue(verify_ack(response.read(),decode_file(packet,lambda _:KEY),KEY))
            self.assertEqual(self.store.boot_window(MID,SERIAL)[0][0]['samples'],12)
        finally:
            connection.close();listener.shutdown();listener.server_close();worker.join(3)
    def test_native_http_absolute_deadline_rejects_before_committing(self):
        from . import onboard_receiver as receiver
        packet=self.packet();listener=server('127.0.0.1',0,OnboardStore(self.path),{DEVICE:DeviceProfile(MID,KEY)},
            collector_store=self.store,collector_profiles=self.profiles,native_cleartext=True)
        worker=threading.Thread(target=listener.serve_forever,daemon=True);worker.start()
        connection=HTTPConnection('127.0.0.1',listener.server_port,timeout=3)
        try:
            # The actual handler sees a request older than its fixed budget.
            # No real network timeout wait or database success is fabricated.
            with patch.object(receiver.time,'monotonic',side_effect=[0,121]):
                connection.request('POST','/upload/native-v1',packet,{'Content-Type':MEDIA_TYPE})
                response=connection.getresponse();self.assertEqual(response.status,408);response.read()
            self.assertEqual(self.store.saved_logs(MID,SERIAL)['files'],[])
        finally:
            connection.close();listener.shutdown();listener.server_close();worker.join(3)
    def test_offline_mowing_fixture_backlog_after_pc_and_wifi_outages(self):
        # Source time advances; this is a simulation, not a real mowing test.
        backlog=[self.packet(number,range(number*12,(number+1)*12)) for number in range(31)]
        for raw in backlog[15:]:self.store.accept(raw,self.profiles)
        reopened=CollectorStore(self.path)
        for raw in reversed(backlog):reopened.accept(raw,self.profiles)
        sessions,chosen,rows=reopened.boot_window(MID,SERIAL)
        self.assertEqual(len(rows),372)
        self.assertEqual(rows[-1][0]['ms_raw']-rows[0][0]['ms_raw'],1855000)
        self.assertEqual([row[0]['cycle'] for row in rows],list(range(372)))
        self.assertEqual(sessions[0]['samples'],372)
        # A later actual native boot remains a separate run.
        reopened.accept(self.packet(32,range(12),boot=43),self.profiles)
        self.assertEqual(len(reopened.boot_window(MID,SERIAL)[0]),2)


if __name__=='__main__':unittest.main()
