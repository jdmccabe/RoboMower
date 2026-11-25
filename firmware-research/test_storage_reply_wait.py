"""Deadline changes preserve guarded bytes, matching and no-replay semantics."""
import asyncio
from pathlib import Path
import struct
import unittest
from unittest.mock import AsyncMock,patch

import storage_reply_wait as h
import native_autofota_install as fixed
import waited_cached_radio_install as trial


class Binding(unittest.TestCase):
    def test_exact_operations_have_bounded_deadlines(self):
        for operation in h.STORAGE:self.assertEqual(h.deadline(operation),60)
        for operation in ((4664,10),(4664,11)):self.assertEqual(h.deadline(operation),30)
        for operation in ((96,0),(4562,0),(5296,8),(4826,7),None):self.assertEqual(h.deadline(operation),10)

    def test_only_existing_guarded_worker_classes_can_be_bound(self):
        with self.assertRaises(RuntimeError):h.bind(object)
        _,kernel=trial.adapter(Path('.'),{'mode':'diagnostic'})
        self.assertTrue(issubclass(kernel.PassiveSession,h.worker.WorkerSession))
        self.assertEqual(kernel.PRIVATE,trial.host.PRIVATE)
        self.assertNotEqual(kernel.PRIVATE,fixed.PRIVATE)


class Lifecycle(unittest.IsolatedAsyncioTestCase):
    def session(self):
        _,kernel=trial.adapter(Path('.'),{'mode':'diagnostic'})
        spec=fixed.adapter().bundle('diagnostic',signed=True)
        return kernel.PassiveSession(type('Client',(),{'write_gatt_char':AsyncMock()})(),spec)

    async def test_timed_out_read_is_sent_once_and_not_retried(self):
        session=self.session();session.queue=type('Queue',(),{'get':AsyncMock(side_effect=TimeoutError('Late peer'))})()
        actual=asyncio.timeout;deadlines=[]
        def timeout(seconds):deadlines.append(seconds);return actual(seconds)
        with patch.object(h.worker.asyncio,'timeout',timeout):
            with self.assertRaises(TimeoutError):await session.rpc(4826,4,b'HAND'+struct.pack('<I',512))
        self.assertEqual(deadlines,[60]);self.assertEqual(session.queue.get.await_count,1)
        self.assertEqual(session.client.write_gatt_char.await_count,2)

    async def test_wrong_transaction_reply_cannot_satisfy_current_read(self):
        session=self.session()
        wrong=h.worker.frame(session.channel,b'\1\x55'+struct.pack('<HHBH',4826,4,0,4)+bytes(4))
        session.queue=type('Queue',(),{'get':AsyncMock(side_effect=[wrong,TimeoutError('No current reply')])})()
        with self.assertRaises(TimeoutError):await session.rpc(4826,4,b'HAND'+struct.pack('<I',512))
        self.assertEqual(session.queue.get.await_count,2)

    async def test_directory_entry_read_gets_storage_wait_without_retransmission(self):
        session=self.session();session.queue=type('Queue',(),{'get':AsyncMock(side_effect=TimeoutError('Late listing entry'))})()
        actual=asyncio.timeout;deadlines=[]
        def timeout(seconds):deadlines.append(seconds);return actual(seconds)
        request=h.worker.frame(session.channel,b'\0\xaf'+struct.pack('<HHH',4826,13,4)+b'HAND')
        with patch.object(h.worker.asyncio,'timeout',timeout):
            with self.assertRaises(TimeoutError):await session.exchange(request,lambda _:True)
        self.assertEqual(deadlines,[60]);self.assertEqual(session.queue.get.await_count,1)
        self.assertEqual(session.client.write_gatt_char.await_count,2)

    async def test_stage_keeps_ninety_seconds_and_cannot_repeat(self):
        session=self.session();session.queue=type('Queue',(),{'get':AsyncMock(side_effect=TimeoutError('Lost stage acknowledgement'))})()
        actual=asyncio.timeout;deadlines=[]
        def timeout(seconds):deadlines.append(seconds);return actual(seconds)
        with patch.object(h.worker.asyncio,'timeout',timeout):
            with self.assertRaises(TimeoutError):await session.rpc(4842,1,session.spec['name'].encode().ljust(196,b'\0'))
        sent=session.client.write_gatt_char.await_count
        with self.assertRaises(RuntimeError):await session.rpc(4842,1,session.spec['name'].encode().ljust(196,b'\0'))
        self.assertEqual(deadlines,[90]);self.assertEqual(session.client.write_gatt_char.await_count,sent)

    async def test_write_delete_and_arbitrary_stage_stay_rejected(self):
        for op,args in (((4826,5),b'write'),((4826,7),b'\0map\0'),((4842,1),b'other'.ljust(196,b'\0'))):
            session=self.session()
            with self.subTest(op=op),self.assertRaises(RuntimeError):await session.rpc(*op,args)
            session.client.write_gatt_char.assert_not_awaited()

    async def test_unsent_cleanup_checks_public_role_without_second_logout(self):
        record={'mode':'diagnostic'};_,kernel=trial.adapter(Path('.'),record)
        session=type('Session',(),{'stage_sent':False,'service':AsyncMock(return_value=b'\0'),'close_link':AsyncMock()})()
        client=type('Client',(),{'stop_notify':AsyncMock()})()
        with patch.object(trial,'save'):
            await kernel.startup.close(client,session,record)
        session.service.assert_awaited_once_with(4664,0);session.close_link.assert_awaited_once()


if __name__=='__main__':unittest.main()
