import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import record_json as h


class Records(unittest.TestCase):
    def test_round_trip_and_replace(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'result.json'
            h.save(path, {'old':True});h.save(path, {'new':[1,False]})
            self.assertEqual(json.loads(path.read_text()),{'new':[1,False]})
            self.assertEqual(list(Path(d).iterdir()),[path])

    def test_windows_sharing_conflict_retries_only_same_pending_rename(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'result.json';real=Path.replace;calls=[]
            def replace(p,target):
                calls.append((p,target,p.read_bytes()))
                if len(calls)==1:
                    error=PermissionError('Reader holds destination');error.winerror=32;raise error
                return real(p,target)
            with patch.object(Path,'replace',replace),patch.object(h.time,'sleep') as sleep:
                h.save(path,{'complete':True})
            self.assertEqual(len(calls),2);self.assertEqual(calls[0],calls[1])
            sleep.assert_called_once_with(.05)

    def test_persistent_conflict_preserves_previous_record(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'result.json';h.save(path,{'old':True})
            error=PermissionError('Denied');error.winerror=5
            with patch.object(Path,'replace',side_effect=error) as replace,patch.object(h.time,'sleep'):
                with self.assertRaises(PermissionError):h.save(path,{'new':True})
            self.assertEqual(replace.call_count,6)
            self.assertEqual(json.loads(path.read_text()),{'old':True})
            self.assertEqual(list(Path(d).iterdir()),[path])

    def test_other_errors_are_not_retried(self):
        for error in (PermissionError('Not a Windows sharing conflict'),OSError('Disk failure')):
            with self.subTest(error=type(error).__name__),tempfile.TemporaryDirectory() as d:
                path=Path(d)/'result.json'
                with patch.object(Path,'replace',side_effect=error) as replace,patch.object(h.time,'sleep') as sleep:
                    with self.assertRaises(type(error)):h.save(path,{})
                self.assertEqual(replace.call_count,1);sleep.assert_not_called()

    def test_serialization_failure_leaves_old_record(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'result.json';h.save(path,{'old':True})
            with self.assertRaises(TypeError):h.save(path,object())
            self.assertEqual(json.loads(path.read_text()),{'old':True})
            self.assertEqual(list(Path(d).iterdir()),[path])


if __name__=='__main__':unittest.main()
