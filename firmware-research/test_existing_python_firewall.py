"""Fixture-only effective-policy admission; never queries or changes Windows."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import existing_python_firewall as host

CONFIG = dict(bind='192.168.50.10', client_network='192.168.1.0/24', port=59747)
PROGRAM = r'C:\Python314\python.exe'


def policy():
    return dict(bind=CONFIG['bind'], program=PROGRAM, profile='Public', rules=[dict(
        name='existing owner rule', enabled=True, direction='Inbound', action='Allow', profiles=['Public'],
        protocol='TCP', local_ports=['Any'], remote_ports=['Any'], local_addresses=['Any'], remote_addresses=['Any'])])


class Admission(unittest.TestCase):
    def test_exact_actual_program_active_profile_and_tcp_allowance_match(self):
        self.assertEqual(host.matching_rule(policy(), CONFIG, PROGRAM), 'existing owner rule')

    def test_program_bind_or_active_profile_mismatch_is_refused(self):
        for changed in (dict(program=r'C:\other\python.exe'), dict(bind='192.168.1.2'), dict(profile='DomainAuthenticated')):
            with self.subTest(changed=changed), self.assertRaises(RuntimeError):
                host.matching_rule(policy() | changed, CONFIG, PROGRAM)

    def test_disabled_wrong_direction_action_profile_protocol_and_scope_are_refused(self):
        for changed in (dict(enabled=False), dict(direction='Outbound'), dict(action='Block'), dict(profiles=['Private']),
                        dict(protocol='UDP'), dict(local_ports=['8321']), dict(remote_ports=['443']),
                        dict(local_addresses=['127.0.0.1']), dict(remote_addresses=['192.168.1.2'])):
            document = policy()
            document['rules'][0].update(changed)
            with self.subTest(changed=changed), self.assertRaises(RuntimeError):
                host.matching_rule(document, CONFIG, PROGRAM)

    def test_canonical_private_network_is_required(self):
        for changed in (dict(bind='8.8.8.8'), dict(client_network='192.168.1.1/24'), dict(port=80)):
            with self.subTest(changed=changed), self.assertRaises((RuntimeError, ValueError)):
                host.matching_rule(policy(), CONFIG | changed, PROGRAM)


class Lifecycle(unittest.IsolatedAsyncioTestCase):
    async def test_close_leaves_policy_unchanged_and_start_is_not_replayed(self):
        with tempfile.TemporaryDirectory() as temp:
            run = Path(temp)/'firewall'
            instance = host.ExistingPythonAllowance(run, CONFIG)
            with patch.object(host, 'inspect_policy', return_value=dict(policy_changed=False)) as query:
                await instance.start()
                await instance.close()
                with self.assertRaisesRegex(RuntimeError, 'replayed'):
                    await instance.start()
            query.assert_called_once_with(CONFIG)
            self.assertIn('existing_policy_unchanged', (run/'firewall-state.json').read_text())


if __name__ == '__main__':
    unittest.main(verbosity=2)
