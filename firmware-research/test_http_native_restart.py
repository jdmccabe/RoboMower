"""Reuse actual native restart and owner/form guards for the current image."""
import asyncio
import http_native_restart as h
native=h.package.isolated('test_owner_power_cycle');native.owner=h.cycle
class NativePower(native.NativePower):pass
class HostGuards(native.HostGuards):pass
class ReaderTests(native.ReaderTests):loop_factory=asyncio.SelectorEventLoop
# Reuse the existing form assertions with only its declared helper filename
# rebound to the current exact-image adapter.
import types
from pathlib import Path
old=h.package.ROOT/'test_owner_power_cycle_form.py'
text=old.read_text(encoding='utf-8').replace('import owner_power_cycle_form as ui','ui=BOUND_UI')
text=text.replace("'owner_power_cycle.py'","'http_native_restart.py'")
text=text.replace("str(ui.cycle.ROOT / 'http_native_restart.py')","str(Path(h.__file__))")
namespace={'BOUND_UI':h.ui,'h':h,'__name__':'_http_restart_forms'}
exec(compile(text,str(old)+':fixed-current-adapter','exec'),namespace)
class FormTests(namespace['FormTests']):pass

import unittest
from types import SimpleNamespace
class BindingTests(unittest.TestCase):
    def test_real_characteristic_binding_uses_discovered_flow_control(self):
        seen=[]
        def characteristic(uuid):seen.append(uuid);return SimpleNamespace(properties=['write'])
        session=h.cycle.CycleSession(SimpleNamespace(services=SimpleNamespace(get_characteristic=characteristic)))
        self.assertEqual(seen,[h.WRITE]);self.assertTrue(session.flow['response'])
        self.assertEqual(len(session.inspection),128)
