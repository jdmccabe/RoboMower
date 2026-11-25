"""Focused native Pause scope checks; no transport, key or hardware."""
from copy import deepcopy
import struct
import unittest
from unittest.mock import patch

from ble_status import frame
import native_pause_once as host


def packet(op, data=b''):
    return frame(1, b'\0\xaf'+struct.pack('<HHH', *op, len(data))+data)


def snapshot():
    rows = []
    overrides = {'state':6, 'driver':1, 'battery':84, 'operator':True}
    for declaration in host.preflight.definitions()['methods']:
        gate = declaration['gate']
        value = overrides.get(gate['id'], gate.get('equals'))
        rows.append({'name':declaration['name'], 'result':0, 'values':{gate['field']:{'value':value}}})
    return {'queries':rows}


class PauseTests(unittest.TestCase):
    def test_offline_default_checks_exact_metadata_without_hardware(self):
        with patch.object(host, 'pause', side_effect=AssertionError('Unexpected hardware')):
            self.assertEqual(host.main([]), 0)

    def test_start_install_host_edit_and_arbitrary_reads_are_blocked(self):
        session = host.PauseSession(None)
        for op in ((4586,4), (4586,15), (4562,0), (4842,1), (4826,2), (5296,4), (5296,8), (5826,1)):
            with self.subTest(op=op), self.assertRaisesRegex(RuntimeError, 'Outside fixed Pause'):
                session.prepare_request(packet(op))
        self.assertFalse(session.counts)

    def test_pause_requires_arming_zero_arguments_and_unused_claim(self):
        session = host.PauseSession(None)
        with self.assertRaisesRegex(RuntimeError, 'Outside fixed Pause'):
            session.prepare_request(packet(host.PAUSE))
        session.pause_armed = True
        with self.assertRaisesRegex(RuntimeError, 'Outside fixed Pause'):
            session.prepare_request(packet(host.PAUSE, b'\1'))
        session.prepare_request(packet(host.PAUSE))
        with self.assertRaisesRegex(RuntimeError, 'cannot be replayed'):
            session.prepare_request(packet(host.PAUSE))

    def test_authentication_is_one_service_attempt_and_trace_is_redacted(self):
        session = host.PauseSession(None)
        with self.assertRaisesRegex(RuntimeError, 'Outside fixed Pause'):
            session.prepare_request(packet((4664,10), b'\3'))
        session.prepare_request(packet((4664,10), b'\2'))
        with self.assertRaisesRegex(RuntimeError, 'cannot be replayed'):
            session.prepare_request(packet((4664,10), b'\2'))
        session.authenticating = True
        session.report['sent_packets'].append('fixture credential')
        self.assertEqual(session.report['sent_packets'], ['<service authentication redacted>'])

    def test_normal_pause_admission_does_not_imply_installation_readiness(self):
        sample = snapshot()
        self.assertEqual(host.admit(sample, 0)['state'], 6)
        self.assertFalse(host.preflight.eligible(sample['queries']))
        for index, declaration in enumerate(host.preflight.definitions()['methods']):
            if declaration['gate']['id'] == 'operator': continue
            changed = deepcopy(sample)
            field = declaration['gate']['field']
            changed['queries'][index]['result'] = 5
            with self.subTest(field=field), self.assertRaisesRegex(RuntimeError, 'type/result'):
                host.admit(changed, 0)
        changed = deepcopy(sample)
        changed['queries'][2]['values']['errorCode']['value'] = 3
        with self.assertRaisesRegex(RuntimeError, 'precondition failed: error'):
            host.admit(changed, 0)


if __name__ == '__main__':
    unittest.main(verbosity=2)
