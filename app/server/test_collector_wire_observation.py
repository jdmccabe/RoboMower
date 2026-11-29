"""Passive PC wire classification; no mower, negotiation or firmware action."""
import json
import socket
import unittest
from .onboard_receiver import native_wire_shape
from . import test_collector_http as fixtures
from .collector_link import frame

class PrefixTests(unittest.TestCase):
    def test_classifier_returns_only_enum_and_never_body_content(self):
        for raw,expected in ((b'', 'empty'),(b'POST /upload/native-v1','http_prefix'),
            (b'\x02\xfd'+b'private'*6,'native_frame_prefix'),(b'\x16\x03','tls_prefix'),(b'secret','other_prefix')):
            self.assertEqual(native_wire_shape(raw),expected)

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
WireObservationTests.test_native_prefix_has_no_authentication_or_import=native_prefix
WireObservationTests.test_peek_does_not_consume_or_change_authenticated_http=peek_http
WireObservationTests.test_empty_connection_is_distinguished_from_import=empty_connection
if __name__=='__main__':unittest.main()
