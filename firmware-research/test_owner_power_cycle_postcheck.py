import gzip
import unittest

from owner_power_cycle import frame
import owner_power_cycle_postcheck as post
from test_owner_power_cycle import packet


class PublicPostcheck(unittest.TestCase):
    def test_credential_control_and_mutation_requests_are_unconditionally_blocked(self):
        s = post.PublicSession(None)
        s.channel = 1
        s.identity_verified = s.image_verified = s.operator_verified = s.login_attempted = True
        s.cycle_until = float('inf')
        for op, data in [((5130, 8), b'\3'), ((4664, 4), b'\0\0'), ((4664, 10), b'\2'),
                         ((4664, 11), bytes(256)), ((4842, 1), bytes(196)), ((5124, 3), b'\0')]:
            with self.assertRaises(RuntimeError): s.prepare_request(packet(op, data))
        self.assertFalse(s.cycle_sent)

    def test_only_unique_latest_bounded_log_paths_are_selected(self):
        rows = [dict(path=f'LogMultiFile/debug_{i}.log.gzip', size=100, type=0) for i in range(12)]
        rows += [dict(path='Configs/secret', size=100, type=0), dict(rows[0])]
        self.assertEqual([r['path'] for r in post.selected_logs(rows)], [r['path'] for r in rows[4:12]])
        rows.append(dict(rows[11]))
        with self.assertRaises(RuntimeError): post.selected_logs(rows)

    def test_incomplete_or_concatenated_gzip_is_never_an_accepted_closed_log(self):
        raw = gzip.compress(b'known native startup line\n')
        self.assertEqual(post.closed_text(raw), 'known native startup line\n')
        for bad in (raw[:-1], raw + raw):
            with self.assertRaises(RuntimeError): post.closed_text(bad)


if __name__ == '__main__':
    unittest.main()
