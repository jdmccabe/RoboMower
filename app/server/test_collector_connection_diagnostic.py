"""Production link progress through native fake replies, no hardware."""
import unittest
from .collector_runtime import ObservedDataLink
from .test_collector_link import NativePeer,FileSource
from .test_collector_delivery import SERIAL

class ConnectionDiagnosticTests(unittest.TestCase):
    def test_failed_hash_is_reported_without_marking_image_verified(self):
        image=bytes(range(256))*8192
        peer=NativePeer(image,FileSource({}));peer.wrong_hash=0
        link=ObservedDataLink(peer);link.handshake()
        with self.assertRaises(ValueError):link.verify(SERIAL,image)
        status=link.diagnostic()
        self.assertEqual(status['phase'],'image_verification')
        self.assertEqual(status['last_operation'],[5826,1])
        self.assertFalse(status['image_verified'])
        self.assertGreater(status['received_frames'],0)
        self.assertNotIn('payload',repr(status))

if __name__=='__main__':unittest.main()
