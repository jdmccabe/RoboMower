"""Effective-rule validation and owned cleanup; no real firewall or mower."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock,patch

import paused_wifi_policy_phases as host


class Rule(unittest.IsolatedAsyncioTestCase):
    def fixture(self,root):
        state={'phase':'ready','pid':123,'ruleName':'MowerLanTest-'+'a'*32}
        (root/'firewall-state.json').write_text(json.dumps(state))
        (root/'test-config.json').write_text(json.dumps({'mode':'private-lan',**host.controller.NETWORK}))
        return {'enabled':'True','action':'Allow','direction':'Inbound','port':'59747','local':['192.168.50.10'],
                'remote':['LocalSubnet'],'program':str(host.install.PYTHON)}

    async def test_effective_rule_and_configuration_must_match(self):
        with tempfile.TemporaryDirectory(dir=host.install.PRIVATE) as temporary:
            root=Path(temporary);actual=self.fixture(root)
            with patch.object(host,'RULE',root),patch.object(host.subprocess,'run',return_value=Mock(stdout=json.dumps(actual))):
                self.assertEqual(host.ready_rule()['pid'],123)
                actual['port']='12345'
                with patch.object(host.subprocess,'run',return_value=Mock(stdout=json.dumps(actual))):
                    with self.assertRaisesRegex(RuntimeError,'does not match'):host.ready_rule()

    async def test_only_owned_stop_file_and_removed_receipt_close_the_rule(self):
        with tempfile.TemporaryDirectory(dir=host.install.PRIVATE) as temporary:
            root=Path(temporary);self.fixture(root)
            rule=host.ExistingRule(root,host.controller.NETWORK);rule.name='MowerLanTest-'+'a'*32
            async def removed(_):
                self.assertTrue((root/'stop-firewall').exists())
                (root/'firewall-state.json').write_text(json.dumps({'phase':'removed','ruleName':rule.name}))
            with patch.object(host,'RULE',root),patch.object(host.asyncio,'sleep',side_effect=removed):await rule.close()

    async def test_foreign_receipt_is_preserved(self):
        with tempfile.TemporaryDirectory(dir=host.install.PRIVATE) as temporary:
            root=Path(temporary);self.fixture(root)
            rule=host.ExistingRule(root,host.controller.NETWORK);rule.name='MowerLanTest-'+'b'*32
            with patch.object(host,'RULE',root):
                with self.assertRaisesRegex(RuntimeError,'Foreign'):await rule.close()
            self.assertFalse((root/'stop-firewall').exists())

    def test_default_has_no_native_action(self):
        with patch.object(host,'review_data',side_effect=AssertionError('unexpected native/preparation work')):
            self.assertEqual(host.main([]),0)


if __name__=='__main__':unittest.main(verbosity=2)
