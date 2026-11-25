"""Admission checks for one normal restart, no hardware access."""
from copy import deepcopy
import asyncio
import hashlib
import unittest
from unittest.mock import patch
import no_keypad_startup as probe


class Gates(unittest.TestCase):
    def setUp(self):
        probe.package.validate_preparation()
        image=(probe.verifier.ARTIFACTS/'candidate-full.bin').read_bytes()
        files={n:b for mode in probe.package.SPECS for n,b in probe.package.bundle(mode,signed=True)['files'].items()}
        self.record=dict(live_queries=[{'result':0,'text':probe.startup.VERSION},
            {'result':0,'value':123456789},{'result':0,'value':50},
            *[{'result':0,'value':n} for n in (1,0,0,0)]],
            stopped_state=2,active_error=0,driver_owner=0,pin_required=0,power_mode=1,
            service_login_level=2,operator_pin_requests_sent=0,no_installer_staged=True,restart_transmission_begun=False,
            before_blocks=[dict(offset=o,sha256=hashlib.sha256(image[o:o+0x4000]).hexdigest()) for o in range(0,len(image),0x4000)],
            file_readbacks=[dict(name=n,bytes=len(b),sha256=hashlib.sha256(b).hexdigest()) for n,b in files.items()])

    def test_complete_stopped_record_is_admitted(self):probe.admit_restart(self.record)

    def test_motion_error_driver_owner_pin_power_or_login_changes_stop(self):
        for key,value in (('stopped_state',6),('active_error',15),('driver_owner',245),('pin_required',1),
                          ('power_mode',0),('service_login_level',1),('operator_pin_requests_sent',1)):
            x=deepcopy(self.record);x[key]=value
            with self.assertRaises(RuntimeError):probe.admit_restart(x)

    def test_prior_restart_or_staging_stops(self):
        for key,value in (('no_installer_staged',False),('restart_transmission_begun',True)):
            x=deepcopy(self.record);x[key]=value
            with self.assertRaises(RuntimeError):probe.admit_restart(x)

    def test_incomplete_image_or_signed_source_stops(self):
        for key in ('before_blocks','file_readbacks'):
            x=deepcopy(self.record);x[key]=x[key][:-1]
            with self.assertRaises(RuntimeError):probe.admit_restart(x)


class NativeReader(unittest.TestCase):
    def test_current_reads_accept_actual_schema_widths_including_byte_driver_owner(self):
        values={(4586,2):b'\2',(4586,6):bytes(4),(5000,25):b'\0',(4736,1):b'\0',
                (4674,1):b'\1',(96,0):probe.startup.VERSION.encode()+b'\0',
                (4698,10):(123456789).to_bytes(4,'little'),(4106,20):b'2',
                (5296,6):b'\1',(5296,7):b'\0',(5296,31):b'\0',(5296,38):b'\0'}
        async def read(session,major,minor):return values[(major,minor)]
        record={}
        with patch.object(probe,'getter',read):asyncio.run(probe.current(None,record))
        self.assertEqual(record['driver_owner'],0)
        probe.startup.admit(record['live_queries'])


if __name__=='__main__':unittest.main(verbosity=2)
