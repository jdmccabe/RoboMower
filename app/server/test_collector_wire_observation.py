"""Passive PC wire classification; no mower, negotiation or firmware action."""
import json
import socket
import struct
import time
import unittest
from .onboard_receiver import native_wire_shape,native_wire_metadata
from . import test_collector_http as fixtures
from .collector_link import frame

class PrefixTests(unittest.TestCase):
    def test_classifier_returns_only_enum_and_never_body_content(self):
        for raw,expected in ((b'', 'empty'),(b'POST /upload/native-v1','http_prefix'),
            (b'\x02\xfd'+b'private'*6,'native_frame_prefix'),(b'\x16\x03','tls_prefix'),(b'secret','other_prefix')):
            self.assertEqual(native_wire_shape(raw),expected)

    def test_metadata_checks_header_and_exposes_no_endpoint_name_or_channel_id(self):
        packet=frame(0,b'\x14'+struct.pack('<II',123,51)+b'WifiBle\0',0)
        result=native_wire_metadata(packet)
        self.assertEqual(result['target_type'],51);self.assertEqual(result['opcode'],20)
        self.assertTrue(result['native_header_valid']);self.assertTrue(result['full_frame_valid'])
        self.assertNotIn('WifiBle',json.dumps(result));self.assertNotIn('channel',result)
        broken=bytearray(packet);broken[9]^=1
        self.assertEqual(native_wire_metadata(broken),{'kind':'native_frame_prefix','native_header_valid':False})
    def test_endpoint_role_is_a_boolean_not_an_identifier(self):
        for endpoint,native,custom in ((0x80280202,True,False),(0x80280281,False,True)):
            packet=frame(0,b'\0'+struct.pack('<I',endpoint),0)
            result=native_wire_metadata(packet)
            self.assertEqual(result['native_internal_endpoint'],native)
            self.assertEqual(result['custom_http_endpoint'],custom)
            self.assertNotIn(str(endpoint),json.dumps(result))
    def test_framed_http_is_identified_without_retaining_content(self):
        raw=frame(77,b'POST /upload/native-v1 HTTP/1.0\r\nprivate-secret',1)
        result=native_wire_metadata(raw)
        self.assertTrue(result['native_payload_http']);self.assertNotIn('private-secret',json.dumps(result))

class WireObservationTests(unittest.TestCase):
    setUp=fixtures.HttpReceiverTests.setUp
    setup_plan=fixtures.HttpReceiverTests.setup_plan
    listener=fixtures.HttpReceiverTests.listener
    packet=fixtures.HttpReceiverTests.packet
    send=fixtures.HttpReceiverTests.send
    wait=fixtures.HttpReceiverTests.wait

def native_prefix(self):
    listener=self.listener()
    with socket.create_connection(('127.0.0.1',self.port),timeout=3) as connection:
        connection.sendall(frame(0,b'\x14'+bytes(8)+b'WifiBle\0',0)+b'\n')
        connection.recv(4096)
    self.wait(lambda:listener.status()['active_uploads']==0 and listener.status()['last_wire_shape']=='native_frame_prefix')
    self.assertEqual(listener.status()['session_samples'],0)
    self.assertEqual(listener.status()['last_wire_metadata']['opcode'],20)
    self.assertNotIn('WifiBle',json.dumps(listener.status()))

def peek_http(self):
    listener=self.listener();status,ack=self.send(self.packet())
    self.assertEqual(status,200);self.assertTrue(ack)
    self.wait(lambda:listener.status()['session_samples']==12 and listener.status()['last_wire_shape']=='http_prefix')

def empty_connection(self):
    listener=self.listener()
    with socket.create_connection(('127.0.0.1',self.port),timeout=3) as connection:connection.shutdown(socket.SHUT_WR);connection.recv(1)
    self.wait(lambda:listener.status()['last_wire_shape']=='empty' and listener.status()['active_uploads']==0)
    self.assertEqual(listener.status()['completed_connections'],0)
def fragmented_control(self):
    listener=self.listener();packet=frame(0,b'\x14'+struct.pack('<II',123,51)+b'WifiBle\0',0)
    with socket.create_connection(('127.0.0.1',self.port),timeout=3) as connection:
        connection.sendall(packet[:17]);time.sleep(.04);connection.sendall(packet[17:]+b'\n');connection.recv(4096)
    self.wait(lambda:listener.status()['active_uploads']==0 and listener.status()['last_wire_metadata'] is not None)
    data=listener.status()['last_wire_metadata']
    self.assertTrue(data['full_frame_valid']);self.assertEqual(data['target_type'],51)
    self.assertEqual(listener.status()['session_samples'],0)
WireObservationTests.test_fragmented_control_is_observed_without_consumption=fragmented_control
WireObservationTests.test_native_prefix_has_no_authentication_or_import=native_prefix
WireObservationTests.test_peek_does_not_consume_or_change_authenticated_http=peek_http
WireObservationTests.test_empty_connection_is_distinguished_from_import=empty_connection
if __name__=='__main__':unittest.main()
