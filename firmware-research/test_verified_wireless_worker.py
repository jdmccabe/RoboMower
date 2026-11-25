"""Offline matched-worker admission, one-shot and full-image proof gates."""
from datetime import datetime,timezone
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import AsyncMock,patch
import verified_wireless_worker as host
from ble_status import frame

def blocks(image):return [dict(offset=o,sha256=host.package.sha(image[o:o+0x4000])) for o in range(0,0x200000,0x4000)]
def queries(connection=0):
    return [dict(name='node_version',result=0,text=host.startup.VERSION),dict(name='serial',result=0,value=123456789),
        dict(name='battery',result=0,value=69),dict(name='fota_state',result=0,value=1),dict(name='connection',result=0,value=connection),
        dict(name='auto_apply',result=0,value=0),dict(name='apply_later',result=0,value=0)]
def prepared(spec):
    return dict(no_active_debugger=True,recovery_pico_present=True,before_blocks=blocks(spec['before']),
        file_readbacks=[dict(name=n,bytes=len(d),sha256=host.package.sha(d)) for n,d in spec['files'].items()],
        expected_before_sha256=spec['before_sha'],expected_after_sha256=spec['after_sha'],
        live_queries=queries(),power_measurement_utc=datetime.now(timezone.utc).isoformat())
def completed(spec):
    return dict(mode='diagnostic',stage_acknowledged=True,stage_rpc_result=0,stage_reply_bytes=0,restart_frame_transmitted=True,
        staged_payload_name=spec['name'],staged_payload_sha256=host.package.sha(spec['payload']),after_blocks=blocks(spec['target']),
        status='SIGNED_WORKER_TARGET_WIRELESSLY_VERIFIED_OWN_STAGE_RETIRED',stage_retirement_acknowledged=True,final_login_level='00')

class Admission(unittest.TestCase):
    def test_default_and_missing_readiness_never_access_hardware(self):
        with patch.object(host,'preparation',return_value={}),patch.object(host,'no_debugger',side_effect=AssertionError('process access')):
            self.assertEqual(host.main([]),0)
            with self.assertRaises(RuntimeError):host.main(['--execute'])

    def test_preimage_requires_fresh_power_exact_files_and_all_blocks(self):
        spec=host.package.bundle('diagnostic',signed=True);good=prepared(spec);host.preimage(good,spec)
        for changed in (dict(good,before_blocks=[]),dict(good,recovery_pico_present=False),dict(good,file_readbacks=[]),
                        dict(good,power_measurement_utc='2000-01-01T00:00:00+00:00'),dict(good,stage_may_have_been_sent=True)):
            with self.assertRaises(RuntimeError):host.preimage(changed,spec)

    def test_unknown_startup_or_changed_target_prevents_stage_retirement(self):
        spec=host.package.bundle('diagnostic',signed=True)
        with tempfile.TemporaryDirectory(dir=host.PRIVATE) as directory,patch.object(host,'PRIVATE',Path(directory)):
            run=Path(directory)/'trial';run.mkdir();host.claim('diagnostic').write_text(json.dumps(dict(run=str(run))))
            record=completed(spec)
            with patch.object(host.config_cycle,'classify',return_value={'kind':'UNEXPLAINED_STARTUP_SEQUENCE'}):
                with self.assertRaises(RuntimeError):host.owned(run,record)
            with patch.object(host.config_cycle,'classify',return_value={'kind':'SINGLE_MAIN_START'}):
                record['after_blocks']=[]
                with self.assertRaises(RuntimeError):host.owned(run,record)

    def test_restore_requires_accepted_diagnostic_and_retired_stage(self):
        spec=host.package.bundle('diagnostic',signed=True)
        with tempfile.TemporaryDirectory(dir=host.PRIVATE) as directory,patch.object(host,'PRIVATE',Path(directory)),\
             patch.object(host.config_cycle,'classify',return_value={'kind':'SINGLE_MAIN_START'}):
            run=Path(directory)/'trial';run.mkdir();host.claim('diagnostic').write_text(json.dumps(dict(run=str(run))))
            record=completed(spec);host.save(run/'result.json',record);host.require_diagnostic()
            record['stage_retirement_acknowledged']=False;host.save(run/'result.json',record)
            with self.assertRaises(RuntimeError):host.require_diagnostic()

    def test_detached_setup_requires_both_usb_absence_and_signal_lead_confirmation(self):
        good=dict(probe_mode='detached',recovery_pico_present=False,usb_pico_absent=True,pico_signal_leads_detached=True)
        host.probe_setup(good)
        for changed in (dict(good,usb_pico_absent=False),dict(good,pico_signal_leads_detached=False),
                        dict(good,recovery_pico_present=True),dict(good,probe_mode='unknown')):
            with self.assertRaises(RuntimeError):host.probe_setup(changed)

    def test_detached_claim_is_separate_and_missing_lead_confirmation_never_accesses_usb(self):
        with tempfile.TemporaryDirectory(dir=host.PRIVATE) as directory,patch.object(host,'PRIVATE',Path(directory)),\
             patch.object(host,'preparation',return_value={}),patch.object(host,'no_debugger',side_effect=AssertionError('hardware access')):
            host.claim('diagnostic').write_text('{}');self.assertFalse(host.claim('diagnostic','detached').exists())
            with self.assertRaises(RuntimeError):host.main(['--execute','--owner-ready','--probe-mode','detached'])

class Protocol(unittest.IsolatedAsyncioTestCase):
    async def test_stage_acknowledgement_loss_never_sends_restart(self):
        spec=host.package.bundle('diagnostic',signed=True);session=type('Session',(),dict(spec=spec))()
        session.rpc=AsyncMock(side_effect=TimeoutError('lost stage ack'))
        with tempfile.TemporaryDirectory(dir=host.PRIVATE) as directory,patch.object(host,'PRIVATE',Path(directory)),\
             patch.object(host,'send_restart_once',new=AsyncMock()) as restart:
            record=prepared(spec)
            with self.assertRaises(TimeoutError):await host.activate_once(session,Path(directory),record,lambda:None)
            restart.assert_not_awaited();self.assertTrue(host.claim('diagnostic').exists());self.assertTrue(record['stage_may_have_been_sent'])

    async def test_acknowledged_fixed_stage_gets_one_restart_and_cannot_replay(self):
        spec=host.package.bundle('diagnostic',signed=True);session=type('Session',(),dict(spec=spec))()
        session.rpc=AsyncMock(return_value=(0,b''))
        with tempfile.TemporaryDirectory(dir=host.PRIVATE) as directory,patch.object(host,'PRIVATE',Path(directory)),\
             patch.object(host,'send_restart_once',new=AsyncMock()) as restart:
            record=prepared(spec);await host.activate_once(session,Path(directory),record,lambda:None)
            session.rpc.assert_awaited_once_with(4842,1,spec['name'].encode().ljust(196,b'\0'));restart.assert_awaited_once()
            with self.assertRaises(RuntimeError):await host.activate_once(session,Path(directory),record,lambda:None)
            self.assertEqual(restart.await_count,1)

    async def test_fresh_status_rejects_idle_connected_for_programming(self):
        for connection in (0,2):
            session=type('Session',(),dict(channel=55))();values=queries(connection);index=0
            async def exchange(request,_predicate):
                nonlocal index
                item=values[index];major,minor=struct.unpack('<HH',request[12:16]);index+=1
                body=(item['text'].encode()+b'\0') if 'text' in item else struct.pack('<I',item['value'])
                return frame(55,b'\1\xaf'+struct.pack('<HHBH',major,minor,0,len(body))+body)
            session.exchange=exchange
            with patch.object(host.startup,'keep_awake',new=AsyncMock()):
                if connection==0:
                    record={};await host.fresh_status(session,record);self.assertEqual(record['battery_percent'],69)
                else:
                    with self.assertRaises(RuntimeError):await host.fresh_status(session,{})

    async def test_all_blocks_are_required_and_mismatch_stops_before_later_blocks(self):
        spec=host.package.bundle('diagnostic',signed=True);image=spec['target'];calls=[]
        async def fingerprint(_session,offset):calls.append(offset);return bytes.fromhex(host.package.sha(image[offset:offset+0x4000]))
        with patch.object(host.verifier,'read_fingerprint',new=fingerprint),patch.object(host.startup,'keep_awake',new=AsyncMock()):
            record={};await host.fingerprint_image(None,image,record,'after_blocks',lambda:None)
            self.assertEqual(calls,list(range(0,0x200000,0x4000)));self.assertEqual(len(record['after_blocks']),128)
        with patch.object(host.verifier,'read_fingerprint',new=AsyncMock(return_value=bytes(32))) as bad,\
             patch.object(host.startup,'keep_awake',new=AsyncMock()):
            with self.assertRaises(RuntimeError):await host.fingerprint_image(None,image,{},'after_blocks',lambda:None)
            bad.assert_awaited_once()

if __name__=='__main__':unittest.main(verbosity=2)
