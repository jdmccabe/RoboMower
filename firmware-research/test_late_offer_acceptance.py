"""Independent unsigned pair checks. No live receiver, signing or mower access."""
from hashlib import sha256
import json
import unittest
from unittest.mock import patch

import prepare_late_offer as candidate
import test_http_native_workers as worker
import test_pull_timing as timing
from app.server import collector_http, collector_plan, logger_install
from app.server.collector_link import VERSION
from app.server.validation import fingerprint


UPDATE = '2957d89e924616d8077d4da5530d08f385a6d7a60384ad261cb5e9d89908dcb7'
RESTORE = '5f3e591b6daca8cc0c7738d27b0d30adc3753b7f32ff262971676b1e013ee846'
BLOCKS = '7aeb04adabf4d0c9a59219a3c73b3198bbe3cc4110368a8a9d049a60fac2efca'


def blocks(image):
    return [dict(offset=i, sha256=sha256(image[i:i+16384]).hexdigest())
            for i in range(0, len(image), 16384)]


class ExactPair(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not __debug__:
            raise RuntimeError('VM requires assertions')
        with patch.object(worker, 'PAIR', str(candidate.PAIR)):
            cls.update, _, cls.old, cls.new = worker.sealed('diagnostic')
            cls.restore, _, before, after = worker.sealed('restore')
        assert before == cls.new and after == cls.old == candidate.CURRENT.read_bytes()
        assert sha256(cls.old).hexdigest() == collector_http.FRAMED_PULL_IMAGE_SHA
        assert sha256(cls.new).hexdigest() == candidate.TARGET
        assert sha256(cls.update).hexdigest() == UPDATE and sha256(cls.restore).hexdigest() == RESTORE
        assert len(cls.old) == len(cls.new) == 2097152

    def test_readback_matrix_and_legacy_contract(self):
        old, new = blocks(self.old), blocks(self.new)
        self.assertEqual(fingerprint(old), logger_install.AFTER)
        self.assertEqual(fingerprint(new), BLOCKS)
        self.assertEqual([i for i in range(128) if old[i] != new[i]], [123, 127])
        offsets = [i for i in range(len(self.old)) if self.old[i] != self.new[i]]
        manifest = json.loads((candidate.PAIR/'manifest.json').read_bytes())
        self.assertEqual(offsets, manifest['image']['changed_offsets'])
        self.assertEqual([i for i in offsets if not 0x1ecadc <= i < 0x1ecba4],
                         [0x1fff08, 0x1fff0c])
        self.assertNotIn('cxu-' + RESTORE[:16] + '.bin', logger_install.RETAINED)
        self.assertNotIn(candidate.TARGET, collector_http.framed_updates())
        # In-memory fixture, never saved as a receipt or passed to activate().
        for image, correct, wrong in ((self.new,new,old), (self.old,old,new)):
            receipt = dict(status='OWNER_NETWORK_STATUS_READ_ONLY_CAPTURED', hardware_contacted=True,
                pin_requests=0, ack_requests=0, firmware_requests=0, settings_requests=0,
                motion_requests=0, link_close_verified=True, network=dict(magic=0x31544852, version=2),
                transport=dict(queries=[dict(name='serial', result=0, value=123),
                                        dict(name='node_version', result=0, text=VERSION.decode())]))
            collector_plan.verified_readback(dict(receipt, blocks=correct), image, 123)
            for evidence in (correct[:-1], wrong, correct[:123]+wrong[123:124]+correct[124:],
                             correct[:127]+wrong[127:]):
                with self.assertRaises(ValueError):
                    collector_plan.verified_readback(dict(receipt, blocks=evidence), image, 123)

    def test_loader_both_directions(self):
        loader = worker.loader
        for payload in (self.update, self.restore):
            staged = loader.staged(payload)
            boot = loader.NativeBoot(staged)
            boot.run()
            self.assertEqual(boot.entered, dict(entry=loader.RAM_ENTRY, msp=loader.RAM_STACK))
            self.assertTrue(bytes(boot.cpu.mem_read(0x20000000,len(payload))) == payload)
            corrupt = bytearray(staged)
            corrupt[-100] ^= 1
            boot = loader.NativeBoot(bytes(corrupt))
            boot.run()
            self.assertIsNone(boot.entered)

    def test_worker_faults_both_directions(self):
        for payload, image in ((self.update,self.old), (self.restore,self.new)):
            for fault in ('identity', 'protection'):
                vm = worker.HttpFlashVM(payload,image,fault=fault)
                self.assertEqual(vm.run(), 'fault')
                self.assertFalse(vm.erases or vm.programs)
            validated = worker.HttpFlashVM(payload,image,stop_validated=True)
            self.assertEqual(validated.run(), 'validated')
            self.assertFalse(validated.erases or validated.programs)
            for fault in ('unlock','erase_error','program_error','silent_drop','busy_timeout'):
                vm = worker.HttpFlashVM(payload,image,fault=fault)
                self.assertEqual(vm.continue_snapshot(validated.validation_snapshot), 'fault')
                self.assertNotEqual(vm.flag(), 0xB6B6)
                self.assertTrue(vm.phase & 0x80000000)
                self.assertTrue(set(vm.erases) <= {0x1e0000})

    def test_candidate_survives_both_simulated_outages(self):
        # Reuse the original 720-sample timing contract on the actual candidate.
        with patch.object(timing.package, 'BUILD', candidate.BUILD):
            trial = timing.PullTimingTests('test_30_minutes_with_empty_probe_outages_and_slow_files')
            trial.target = self.new
            trial.test_30_minutes_with_empty_probe_outages_and_slow_files()

    def test_mock_owner_preflight_and_retained_rollback(self):
        # Only the existing in-memory radio fixture handles the two payloads.
        # The companion bytes are inert size fixtures, never a signature proof.
        import asyncio
        import test_pull_host as mock
        from test_owner_package_transfer import files
        placeholders = [data for name,data in files().items() if name.endswith('.sig')]
        prepared = {}
        for digest, payload, companion in ((UPDATE,self.update,placeholders[0]),
                                          (RESTORE,self.restore,placeholders[1])):
            stem = 'cxu-' + digest[:16]
            prepared[stem+'.bin'] = payload
            prepared[stem+'.sig'] = companion
        trial = mock.PullInstallerTests()
        async def check():
            for rollback in (False, True):
                before, after = (self.new,self.old) if rollback else (self.old,self.new)
                name = 'cxu-' + (RESTORE if rollback else UPDATE)[:16] + '.bin'
                item = dict(name=name, payload=prepared[name], files=prepared,
                            before=before, after=after, before_sha256=sha256(before).hexdigest(),
                            after_sha256=sha256(after).hexdigest())
                for field,value in (('error',161),('driver',1),('battery',24)):
                    state = mock.scope['legacy'].ready()
                    state[field] = value
                    session,radio,record = await trial.run_program(item,state=state,verify_only=rollback)
                    self.assertIn('failure',record)
                    self.assertFalse(session.login_attempted or session.stage_sent or session.cycle_sent)
                    self.assertFalse(set(radio.operations) & mock.host.install.FS)
                session,radio,record = await trial.run_program(item,verify_only=rollback,fault='bad_read')
                self.assertIn('failure',record)
                self.assertTrue(radio.native_files.tripped)
                self.assertFalse(session.stage_sent or session.cycle_sent)
                session,radio,record = await trial.run_program(item,verify_only=rollback)
                self.assertNotIn('failure',record)
                self.assertTrue(session.stage_acknowledged and session.cycle_sent)
                self.assertEqual(record['before_blocks'],blocks(before))
                self.assertEqual(record['pre_stage_blocks'],blocks(before))
                self.assertEqual(radio.operations[mock.host.install.STAGE],1)
                self.assertEqual(radio.operations[mock.host.install.owner.CYCLE],1)
                self.assertEqual(radio.operations[(4826,5)] == 0,rollback)
                self.assertTrue(all(r['verified'] and r['closed'] for r in record['transfer']['files']))
        asyncio.run(check())


if __name__ == '__main__':
    unittest.main()
