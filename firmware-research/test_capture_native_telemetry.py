import struct
import unittest
from ble_status import frame
from capture_native_telemetry import TelemetrySession,definitions,audit_metadata,decode

class TelemetryCaptureTests(unittest.TestCase):
    def test_fixed_getters_match_the_exact_private_metadata(self):
        audit_metadata()
        self.assertEqual(len(definitions()['context']),4)
        self.assertEqual(len(definitions()['sample']),25)

    def test_only_exact_getter_arguments_and_link_operations_are_allowed(self):
        session=TelemetrySession(None)
        for op,args in [((4338,3),b'\x00'),((4338,3),b'\x01'),((5318,7),b'\x00')]:
            session.prepare_request(frame(session.channel,b'\0\xaf'+struct.pack('<HHH',*op,len(args))+args))
        for op,args in [((4338,3),b'\x02'),((5318,7),b'\x01'),((4338,6),b'\x00\0\0'),((4586,4),b''),((4664,10),b''),((5242,12),b'')]:
            with self.assertRaises(RuntimeError):session.prepare_request(frame(session.channel,b'\0\xaf'+struct.pack('<HHH',*op,len(args))+args))
        with self.assertRaises(RuntimeError):session.prepare_request(frame(0,b'\x99',linked=0))

    def test_signed_angles_and_speed_use_their_native_width(self):
        rows={r['key']:r for r in definitions()['sample']}
        values=decode(rows['orientation']['outputs'],struct.pack('<hhh',-123,456,-1800))
        self.assertEqual(values['roll'],{'value':-123,'units':'0.1 deg'})
        self.assertEqual(decode(rows['driver_speed']['outputs'],struct.pack('<h',-200))['speed']['value'],-200)
        with self.assertRaises(RuntimeError):decode(rows['orientation']['outputs'],b'\0')

if __name__=='__main__':unittest.main()
