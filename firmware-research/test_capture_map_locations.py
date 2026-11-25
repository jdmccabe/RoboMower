import struct
import unittest
from capture_map_locations import OPS, LocationSession, decode, definitions
from ble_status import frame
from capture_map_locations import MODEL, check_original_metadata
from capture_map_locations import QUALITY_OPS, QualityLocationSession

class LocationCaptureTests(unittest.TestCase):
    def test_metadata_only_contains_fixed_public_getters(self):
        self.assertEqual(len(definitions()),len(OPS))
        if MODEL.is_file(): check_original_metadata()
    def test_write_start_reset_origin_and_auth_requests_are_denied(self):
        session=LocationSession(None)
        for op in ((4586,4),(5242,3),(5242,12),(6778,18),(4664,10)):
            with self.assertRaises(RuntimeError):session.prepare_request(frame(session.channel,b'\0\xaf'+struct.pack('<HHH',*op,0)))
        with self.assertRaises(RuntimeError):session.prepare_request(frame(session.channel,b'\0\xaf'+struct.pack('<HHH',5242,0,1)+b'\1'))
    def test_signed_coordinates_and_invalid_lengths(self):
        specs=definitions()[(5242,0)][1]
        values=decode(specs,struct.pack('<iii',-123,456,0))
        self.assertEqual(values['x']['value'],-123)
        self.assertEqual(values['accuracy']['value'],0)
        self.assertEqual(values['x']['units'],'mm')
        with self.assertRaises(RuntimeError):decode(specs,b'\0')
    def test_quality_getters_are_separate_and_have_no_write_or_reconnect_path(self):
        self.assertEqual(set(definitions(quality=True)),set(QUALITY_OPS))
        if MODEL.is_file():check_original_metadata(include_quality=True)
        normal=LocationSession(None);quality=QualityLocationSession(None)
        for op in QUALITY_OPS:
            packet=frame(normal.channel,b'\0\xaf'+struct.pack('<HHH',*op,0))
            with self.assertRaises(RuntimeError):normal.prepare_request(packet)
        for op in ((6778,30),(5242,12),(4586,4),(4664,10)):
            with self.assertRaises(RuntimeError):quality.prepare_request(frame(quality.channel,b'\0\xaf'+struct.pack('<HHH',*op,0)))

if __name__=='__main__':unittest.main()
