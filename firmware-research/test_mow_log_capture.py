"""Filtered evidence listing, close/EOF and non-overwrite checks; no hardware."""
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import AsyncMock
import capture_mow_start as capture


def session():
    s=object.__new__(capture.FastLogSession)
    s.report={'queries':[dict(name='node_version',result=0,text=s.expected_node)]}
    return s


class Selection(unittest.TestCase):
    def test_exclusive_older_range_keeps_chronological_order_and_default_four(self):
        files=[dict(path=f'LogMultiFile/debug_{n}.log.gzip',size=4000,type=0) for n in range(20,0,-1)]
        files+=[dict(path='Other/debug_2.log.gzip',size=1,type=0),dict(path='LogMultiFile/debug_3.log.gzip',size=1,type=1)]
        self.assertEqual([x['path'] for x in capture.select_logs(files,17,16)],
                         [f'LogMultiFile/debug_{n}.log.gzip' for n in range(1,17)])
        self.assertEqual(len(capture.select_logs(files)),4)

    def test_count_and_byte_bounds_remain_enforced(self):
        files=[dict(path=f'LogMultiFile/debug_{n}.log.gzip',size=65536,type=0) for n in range(1,5)]
        for count in (0,17,True):
            with self.assertRaises(RuntimeError):capture.select_logs(files,count=count)
        with self.assertRaises(RuntimeError):capture.select_logs(files,count=3)
        with self.assertRaises(RuntimeError):capture.select_logs(files,before=1)
        with self.assertRaises(RuntimeError):capture.select_logs(files,before=0)


class Logs(unittest.IsolatedAsyncioTestCase):
    async def test_prefix_listing_closes_and_never_lists_all_files(self):
        s=session();entry=struct.pack('<IIBII',57,0,0,0,0)+b'LogMultiFile/debug_7.log.gzip\0'
        s.filesystem=AsyncMock(side_effect=[(0,b'\1'),(0,b'aaaa'),(0,entry),(1,b''),(0,b'')])
        await s.list_files()
        self.assertEqual(s.filesystem.call_args_list[1].args,(11,b'\0LogMultiFile/\0'))
        self.assertEqual(s.filesystem.call_args_list[-1].args,(12,b'aaaa'))
        self.assertEqual(s.report['listing_terminal_result'],1)
        self.assertEqual(s.report['files'][0]['size'],57)

    async def test_unrelated_entry_stops_and_closes_without_fallback(self):
        s=session();entry=struct.pack('<IIBII',57,0,0,0,0)+b'private-file\0'
        s.filesystem=AsyncMock(side_effect=[(0,b'\1'),(0,b'aaaa'),(0,entry),(0,b'')])
        with self.assertRaises(RuntimeError):await s.list_files()
        self.assertEqual(s.filesystem.call_args_list[-1].args,(12,b'aaaa'))
        self.assertEqual(s.filesystem.await_count,4)

    async def test_full_bounded_read_eof_and_exclusive_output(self):
        s=session();data=bytes(i%251 for i in range(2000))
        s.filesystem=AsyncMock(side_effect=[(0,b'aaaa'),(0,struct.pack('<I',1800)+data[:1800]),
            (0,struct.pack('<I',200)+data[1800:]),(0,bytes(4)),(0,b'')])
        with tempfile.TemporaryDirectory() as directory:
            p=Path(directory)/'capture.gzip'
            await s.read_file('LogMultiFile/debug_7.log.gzip',2000,p)
            self.assertEqual(p.read_bytes(),data)
            self.assertEqual(s.filesystem.call_args_list[-2].args,(4,b'aaaa'+struct.pack('<I',1)))
            with self.assertRaises(RuntimeError):await s.read_file('LogMultiFile/debug_7.log.gzip',2000,p)
            self.assertEqual(s.filesystem.await_count,5)

    async def test_partial_or_changed_file_is_closed_without_publishing(self):
        for body in (struct.pack('<I',1)+b'x',struct.pack('<I',2)+b'xx'):
            s=session();s.filesystem=AsyncMock(side_effect=[(0,b'aaaa'),(0,body),(0,b'')])
            with tempfile.TemporaryDirectory() as directory:
                p=Path(directory)/'capture.gzip'
                with self.assertRaises(RuntimeError):await s.read_file('LogMultiFile/debug_7.log.gzip',3,p)
                self.assertFalse(p.exists())
                self.assertEqual(s.filesystem.call_args_list[-1].args,(3,b'aaaa'))


if __name__=='__main__':unittest.main(verbosity=2)
