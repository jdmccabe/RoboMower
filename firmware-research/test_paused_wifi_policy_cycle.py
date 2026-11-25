"""Inherited cycle gates and real launch-command construction; no UAC/hardware."""
import types
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock,patch

import paused_wifi_policy_cycle as host

path=Path(__file__).with_name('test_paused_wifi_approved_cycle.py')
source=path.read_text()
assert source.count('import paused_wifi_approved_cycle as host')==1
source=source.replace('import paused_wifi_approved_cycle as host','from paused_wifi_policy_cycle import controller as host')
fixture=types.ModuleType('_policy_cycle_fixture');fixture.__file__=str(path)
exec(compile(source,str(path)+'[policy-corrected-cycle]','exec'),fixture.__dict__)
Sequence=fixture.Sequence


class ChildPolicy(unittest.IsolatedAsyncioTestCase):
    async def test_child_process_has_policy_option_and_same_scoped_helper_cleanup(self):
        with tempfile.TemporaryDirectory(dir=host.install.PRIVATE) as temporary:
            run=Path(temporary)/'firewall'
            firewall=host.PolicyFirewall(run,host.controller.NETWORK)
            process=Mock(poll=Mock(return_value=None))
            def launch(*args,**kwargs):
                command=args[0][-1]
                self.assertIn("'-ExecutionPolicy','Bypass','-File'",command)
                self.assertIn('allow_wifi_transport.ps1',command)
                self.assertIn('-WindowStyle Hidden',command)
                (run/'firewall-state.json').write_text(json.dumps({'phase':'ready'}))
                return process
            async def tick(_):
                if (run/'stop-firewall').exists():(run/'firewall-state.json').write_text(json.dumps({'phase':'removed'}))
            with patch.object(host.frozen.subprocess,'Popen',side_effect=launch) as child,patch.object(host.frozen.asyncio,'sleep',side_effect=tick):
                await firewall.start();await firewall.close()
            child.assert_called_once()
            self.assertIn('range(600)',host.START_SOURCE)
            self.assertTrue((run/'stop-firewall').exists())


if __name__=='__main__':unittest.main(verbosity=2)
