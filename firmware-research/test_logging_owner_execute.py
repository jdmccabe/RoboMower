"""Fixed owner pair transport lifecycle and additional public readiness binding."""
import inspect
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest.mock import patch

import logging_owner_execute as h
import native_autofota_install as prior
from immutable_install_result import save

fixture = prior.isolated('test_logging_collector_execute.py', '_owner_physical_fixture')
fixture.h = h
fixture.fixture.h = h.host
Scope = fixture.Scope
method = 'test_service_authentication_claim_precedes_challenge_and_counters_stay_current'
source = textwrap.dedent(inspect.getsource(getattr(fixture.fixture.Lifecycle, method)))
anchor = 'parent=type(session).__bases__[0]'
assert source.count(anchor) == 1
namespace = dict(vars(fixture.fixture), h=h.host)
exec(compile(source.replace(anchor,
    "parent=next(c for c in type(session).__mro__ if c.__name__=='ClaimedSession').__bases__[0]"),
    __file__ + ':fixed_owner_authentication_fixture', 'exec'), namespace)


class Lifecycle(fixture.Lifecycle):
    test_service_authentication_claim_precedes_challenge_and_counters_stay_current = namespace[method]


class Binding(unittest.TestCase):
    def test_every_captured_driver_writer_preserves_terminal_records(self):
        with tempfile.TemporaryDirectory() as directory:
            _, kernel = h.host.adapter(Path(directory), dict(mode='diagnostic'))
            for writer in (h.base.save, h.host.save, h.install.bound.save, kernel.save):
                self.assertIs(writer, save)

    def test_fresh_observer_waits_only_at_original_public_snapshot(self):
        control = h.isolated('physical_restart_control.py', '_owner_observer_binding_test')
        self.assertIs(control.wait_startup_snapshot, h.readiness.wait_startup_snapshot)
        self.assertIn('wait_startup_snapshot', control.observe_once.__code__.co_names)
        self.assertIn('admit_after', control.observe_once.__code__.co_names)
        self.assertIs(control.observer.save, save)
        self.assertIs(control.trace.save, save)


if __name__ == '__main__':
    unittest.main()
