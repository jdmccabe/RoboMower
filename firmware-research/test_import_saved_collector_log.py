import json
from pathlib import Path
import struct
import tempfile
import unittest

import decode_collector_capture as decoder
from import_saved_collector_log import TRANSFER, inspect
from app.server.collector_history import save_log, saved_logs
from app.server.store import Store
from test_decode_collector_capture import compressed, metadata, record


class SavedCollectorImportTests(unittest.TestCase):
    def setUp(self):
        root = decoder.ROOT / 'private/onboard-logging-20261103'
        root.mkdir(parents=True, exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=root)
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        self.serial = 123456
        self.schema = metadata()
        self.schema['methods'].append({
            'family': 'Orientation', 'command': 'GetSlope',
            'protocol': [{'key':'msgType','value':'4958'},{'key':'subCmd','value':'2'}],
            'inParams': [], 'outParams': [{'name':'slope','type':'angle'}],
        })
        rows = [record(1, 5, {(4958 << 16) | 5: struct.pack('<hhh', -10, 40, 0),
                              (4958 << 16) | 2: struct.pack('<h', 43)}),
                record(2, 5019, {})]
        for row in rows:
            del row['sc']
        self.raw = compressed(rows)
        self.digest = decoder.sha(self.raw)
        self.transfer = {
            'status': TRANSFER, 'expected_mower_identity_matched': True,
            'durable_copy_verified': True, 'lan_login_after_logout': 0,
            'expected': {'sha256': self.digest, 'bytes': len(self.raw), 'samples': 2},
            'wifi_file_sha256': self.digest, 'wifi_file_bytes': len(self.raw),
        }
        self.peer = {
            'endpoint_restored': True, 'final_login_level': '00',
            'queries': [{'name':'serial','value':self.serial,'result':0},
                        {'name':'node_version','text':decoder.VERSION,'result':0}],
        }
        self.write_archive()

    def write_archive(self):
        (self.directory / 'wifi-log-result.json').write_text(json.dumps(self.transfer), encoding='utf-8')
        (self.directory / 'mower-report.json').write_text(json.dumps(self.peer), encoding='utf-8')
        (self.directory / 'wifi-saved-log.cbor.gzip').write_bytes(self.raw)

    def test_normalizes_saved_tilt_and_persists_one_row_per_verified_file(self):
        digest, capture = inspect(self.directory, self.serial, self.schema)
        self.assertEqual(digest, self.digest)
        self.assertEqual(capture['raw_ms_span'], 5014)
        self.assertEqual(capture['samples'][0]['roll_deg'], -1)
        self.assertEqual(capture['samples'][0]['slope_deg'], 4.3)
        self.assertIsNone(capture['samples'][1]['slope_deg'])
        self.assertIsNone(capture['samples'][0]['sc_raw'])
        store = Store(self.directory / 'app.sqlite3')
        self.assertTrue(save_log(store, self.serial, digest, capture))
        original = saved_logs(store, self.serial)
        self.assertFalse(save_log(store, self.serial, digest, capture))
        self.assertEqual(saved_logs(Store(store.path), self.serial), original)
        self.assertIsNone(saved_logs(store, self.serial + 1)['file'])

    def test_wrong_serial_unverified_cleanup_and_changed_bytes_are_refused(self):
        with self.assertRaisesRegex(ValueError, 'different mower'):
            inspect(self.directory, self.serial + 1, self.schema)
        self.peer['endpoint_restored'] = False
        self.write_archive()
        with self.assertRaisesRegex(ValueError, 'cleanup'):
            inspect(self.directory, self.serial, self.schema)
        self.peer['endpoint_restored'] = True
        self.raw = bytes([self.raw[0] ^ 1]) + self.raw[1:]
        self.write_archive()
        with self.assertRaisesRegex(ValueError, 'bytes differ'):
            inspect(self.directory, self.serial, self.schema)


if __name__ == '__main__':
    unittest.main()
