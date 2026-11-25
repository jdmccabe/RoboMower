"""Ordered request proof, byte integrity and native request semantics; no mower."""
import gzip
import json
from pathlib import Path
import tempfile
import unittest

import paused_wifi_config_review as host
from test_startup_config_cycle import NativeTests


class RequestedCycle(unittest.TestCase):
    def known(self):
        return ['t/5/D/InstallerResult.c/109/^1',*[f't/10/D{needle}' for kind,needle in host.prior.frozen.CHAIN[:-1]],'t/5/D/InstallerResult.c/109/^1']

    def check(self,lines,checks=12,corrupt=False):
        with tempfile.TemporaryDirectory(dir=host.install.PRIVATE) as temporary:
            run=Path(temporary);raw=gzip.compress(('\n'.join(lines)+'\n').encode());name='LogMultiFile/debug_1.log.gzip'
            (run/name.replace('/','__')).write_bytes(raw)
            record={'stable_version_checks':checks,'downloaded_logs':[dict(name=name,bytes=len(raw),sha256='bad' if corrupt else host.sha(raw))]}
            return host.classify(run,record)

    def test_ordered_native_request_and_prepare_do_not_infer_countdown(self):
        result=self.check(self.known());self.assertEqual(result['kind'],host.KIND)
        self.assertFalse(result['countdown_log_observed']);self.assertFalse(result['reset_source_register_read'])

    def test_any_missing_native_event_is_refused(self):
        good=self.known()
        for i in range(1,len(good)-1):self.assertFalse(host.accepted(self.check(good[:i]+good[i+1:])))

    def test_wrong_order_and_another_restart_are_refused(self):
        good=self.known();bad=good[:];bad[2],bad[3]=bad[3],bad[2]
        for lines in (bad,good[:-1]+['t/20/D/SystemRestart.c/175/^']+good[-1:]):self.assertFalse(host.accepted(self.check(lines)))

    def test_unknown_third_start_or_unstable_minute_are_refused(self):
        self.assertFalse(host.accepted(self.check(self.known()+self.known()[-1:])))
        self.assertFalse(host.accepted(self.check(self.known(),checks=11)))

    def test_changed_log_is_refused(self):
        with self.assertRaises(ValueError):self.check(self.known(),corrupt=True)

    def test_archived_trace_and_native_code_are_bound(self):
        run=host.controller.ROOT/'diagnostic-20261114T172006864229Z'
        record=json.loads((run/'result.json').read_text())
        self.assertEqual(host.classify(run,record)['kind'],host.KIND)
        spec=host.controller.adapter().bundle('diagnostic',signed=True)
        for a,b in ((0x530a8,0x53174),(0x3ec44,0x3ec70)):
            self.assertEqual(spec['before'][a:b],spec['target'][a:b])


if __name__=='__main__':unittest.main(verbosity=2)
