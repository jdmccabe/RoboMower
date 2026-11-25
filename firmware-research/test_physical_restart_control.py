"""Fresh physical reconnect and no-control-replay tests; no mower."""
from pathlib import Path
import struct
import unittest
from unittest.mock import AsyncMock, patch

import physical_restart_control as h

def packet(op,data=b''):
    return h.original.frame(1,b'\0\xaf'+struct.pack('<HHH',*op,len(data))+data)

class Scope(unittest.TestCase):
    def test_public_observer_cannot_authenticate_reset_save_delete_or_move(self):
        for op,args in (((4664,10),b'\2'),((4664,11),bytes(256)),((4562,0),b''),
                        ((5014,6),b'\0'),((4826,7),b'\0cxu-test.bin\0'),((4586,5),b''),((4736,0),b'\0')):
            with self.subTest(op=op):
                with self.assertRaises(RuntimeError):h.PublicSession(object()).prepare_request(packet(op,args))

    def test_new_claims_do_not_reuse_previous_normal_control(self):
        self.assertNotEqual(h.AUTH_CLAIM,h.original.AUTH_CLAIM)
        self.assertNotEqual(h.RESET_CLAIM,h.original.RESTART_CLAIM)

    def test_default_is_offline(self):
        with patch.object(h.read,'BleakClient',side_effect=AssertionError('Hardware')):
            self.assertEqual(h.main([]),0)

class Lifecycle(unittest.IsolatedAsyncioTestCase):
    async def test_old_main_rpc_is_not_used_after_reset_transmission(self):
        class Client:
            stop_notify=AsyncMock()
        class Auth:
            signature_sent=True
            service=AsyncMock(side_effect=AssertionError('Obsolete Main RPC'))
            close_link=AsyncMock(side_effect=AssertionError('Obsolete Main close'))
        record=dict(restart_transmission_begun=True)
        await h.close_initial(Client(),Auth(),[Auth()],record)
        self.assertTrue(record['obsolete_main_link_not_reused'])
        Client.stop_notify.assert_awaited_once()

    async def test_only_public_connection_failure_can_retry(self):
        action=AsyncMock(side_effect=[TimeoutError('Attach'),None]);record={}
        with patch.object(h,'observe_once',action),patch.object(h.asyncio,'sleep',return_value=None):
            await h.observe_fresh(Path('.'),record,lambda:None,b'')
        self.assertEqual(action.await_count,2)
        self.assertEqual(record['read_only_reconnect_errors'][0]['attempt'],1)

    async def test_lost_reply_after_enable_never_starts_second_observation(self):
        action=AsyncMock(side_effect=TimeoutError('Lost enabled stream'));record=dict(enable_claimed=True)
        with patch.object(h,'observe_once',action):
            with self.assertRaises(TimeoutError):await h.observe_fresh(Path('.'),record,lambda:None,b'')
        self.assertEqual(action.await_count,1)

    async def test_native_readiness_or_classifier_failure_is_not_retried(self):
        action=AsyncMock(side_effect=RuntimeError('Actual state/classifier failure'))
        with patch.object(h,'observe_once',action):
            with self.assertRaises(RuntimeError):await h.observe_fresh(Path('.'),{},lambda:None,b'')
        self.assertEqual(action.await_count,1)

    async def test_uncertain_reset_exit_observes_once_without_resending(self):
        events=[];record={}
        async def send(*_args):
            events.append('one-reset-then-old-physical-exit')
            record['restart_transmission_begun']=True
            raise OSError('Old connection lost')
        async def observe(*_args):
            events.append('fresh-physical-observe')
            record.update(auth_counters_unchanged=True,public_state_and_pin_unchanged=True,
                          last_physical_link_cleanup_verified=True)
        with patch.object(h,'send_once',send),patch.object(h,'observe_fresh',observe),patch.object(h.trace,'save',return_value=None):
            await h.execute(Path('.'),record,b'')
        self.assertEqual(events,['one-reset-then-old-physical-exit','fresh-physical-observe'])
        self.assertEqual(record['old_transport_exit_error_type'],'OSError')
        self.assertEqual(record['status'],'NORMAL_RESTART_FRESH_PHYSICAL_BLE_IMAGE_AND_STARTUP_VERIFIED')

if __name__=='__main__':unittest.main(verbosity=2)
