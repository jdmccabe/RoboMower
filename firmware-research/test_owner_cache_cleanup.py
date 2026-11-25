"""Fixed cache ownership, arming and non-replay guards; no mower."""
from pathlib import Path
import struct
import unittest
from unittest.mock import patch

import owner_cache_cleanup as h
import cleanup_owner_packages as previous
from ble_status import frame


def packet(op,data=b''):return frame(1,b'\0\xaf'+struct.pack('<HHH',*op,len(data))+data)


class Cleanup(unittest.TestCase):
    def test_fixed_sixteen_signed_backups_exclude_current_sources_and_prior_removals(self):
        entries=h.protected_backups()
        self.assertEqual(len(entries),16);self.assertEqual(set(entries),h.core.NAMES)
        self.assertFalse(h.core.NAMES.intersection(previous.NAMES))
        self.assertNotEqual(h.core.PRIVATE,previous.PRIVATE)

    def test_unarmed_or_second_removal_cannot_be_sent(self):
        entries=h.protected_backups();session=h.CacheSession(object(),{},entries)
        name=next(iter(entries));request=packet((4826,7),b'\0'+name.encode()+b'\0')
        with self.assertRaises(RuntimeError):session.prepare_request(request)
        session.remove_armed=name;session.prepare_request(request)
        with self.assertRaises(RuntimeError):session.prepare_request(request)

    def test_unrelated_maps_settings_current_sources_and_mutations_are_rejected(self):
        entries=h.protected_backups()
        for op,args in (((4826,7),b'\0Configs/map.jbor\0'),((4826,7),b'\0cxu-f5e7c0843826a73f.bin\0'),
                        ((4562,0),b''),((4664,10),b'\2'),((4842,1),bytes(196)),((4736,2),b'\0')):
            session=h.CacheSession(object(),{},entries)
            with self.subTest(op=op),self.assertRaises(RuntimeError):session.prepare_request(packet(op,args))

    def test_waits_are_bounded_and_default_is_offline(self):
        session=h.CacheSession(object(),{},h.protected_backups())
        self.assertEqual(session.reply_window(packet((4826,7),b'\0x\0')),60)
        self.assertEqual(session.reply_window(packet((96,0))),10)
        with patch.object(h.core.read,'BleakClient',side_effect=AssertionError('Hardware')):
            self.assertEqual(h.core.main([]),0)


if __name__=='__main__':unittest.main()
