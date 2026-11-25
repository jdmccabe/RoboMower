"""Archived/synthetic log review, native logger argument and cleanup gates."""
import gzip
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import AsyncMock,Mock,patch

import paused_wifi_standby_postcheck as host
from test_native_staged_loader import NativeBoot,STACK,RETURN,IMAGE
from unicorn.arm_const import UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_SP,UC_ARM_REG_LR


class NativePowerLog(NativeBoot):
    def __init__(self,mode):
        self.mode,self.state,self.logged,self.branch=mode,1,[],None
        super().__init__(b'')

    def hook(self,cpu,address,size,user):
        if address == 0x0803FE4E:self.finish(self.state)
        elif address == 0x0803FF6E:self.state=cpu.reg_read(UC_ARM_REG_R1);self.finish(1)
        elif address == 0x0803FA7C:
            value=struct.unpack('<I',bytes(cpu.mem_read(cpu.reg_read(UC_ARM_REG_SP),4)))[0]
            self.logged.append((cpu.reg_read(UC_ARM_REG_R2),value));self.finish(1)
        elif address in (0x0803F256,0x0803F31A,0x0803F364):self.branch=address;cpu.emu_stop()
        elif not 0x0803F20A <= address < 0x0803F256:raise AssertionError(hex(address))

    def run(self):
        self.cpu.reg_write(UC_ARM_REG_SP,STACK);self.cpu.reg_write(UC_ARM_REG_LR,RETURN|1)
        self.cpu.reg_write(UC_ARM_REG_R0,self.mode)
        self.cpu.emu_start(0x0803F20B,RETURN+2,count=1000)


class NativeMeaning(unittest.TestCase):
    def test_line1054_logs_requested_mode4_and_dispatches_to_standby_branch(self):
        image=(host.install.PRIVATE/'images/candidate-full.bin').read_bytes()
        self.assertEqual(image[0x3f20a:0x3f378],IMAGE[0x3f20a:0x3f378])
        for mode,branch in ((4,0x0803F256),(5,0x0803F31A),(2,0x0803F364)):
            vm=NativePowerLog(mode);vm.run()
            self.assertEqual(vm.logged,[(1054,mode)])
            self.assertEqual((vm.state,vm.branch),(mode,branch))
        schema=json.loads((host.install.ROOT/'firmware_preflight_schema.json').read_text())
        row=next(row for row in schema['methods'] if row['key']=='SystemPower.GetPowerMode')
        self.assertIn('"4": "ISYSTEMPOWER_MODE_SWITCH_TO_STANDBY"',json.dumps(row))


class Review(unittest.TestCase):
    def known(self):
        first=['t/5/D/InstallerResult.c/109/^1',*[f't/10/D{needle}'+('4' if kind=='shutdown_countdown' else '')
               for kind,needle in host.frozen.CHAIN],'t/5/D/InstallerResult.c/109/^1']
        return first+['t/20/D/SystemPowerAMG4.c/1054/^4','t/21/D/SystemPowerAMG4.c/1335/^1'],['t/5/D/InstallerResult.c/109/^1']

    def classify(self,groups=None,checks=12,corrupt=False):
        with tempfile.TemporaryDirectory(dir=host.install.PRIVATE) as temporary:
            run=Path(temporary);entries=[]
            for n,lines in enumerate(groups or self.known(),1):
                content=gzip.compress(('\n'.join(lines)+'\n').encode());name=f'LogMultiFile/debug_{n}.log.gzip'
                (run/name.replace('/','__')).write_bytes(content)
                entries.append(dict(name=name,bytes=len(content),sha256='bad' if corrupt else host.sha(content)))
            return host.classify(run,dict(stable_version_checks=checks,downloaded_logs=entries))

    def test_exact_config_cycle_then_standby_start_is_recognized(self):
        self.assertEqual(self.classify()['kind'],host.KIND)

    def test_missing_duplicate_or_misordered_standby_events_are_refused(self):
        first,last=self.known()
        for lines in (first[:-2],first[:-1],first[:-2]+first[-2:][::-1],first+[first[-2]]):
            with self.subTest(lines=lines):self.assertFalse(host.accepted(self.classify((lines,last))))

    def test_unknown_three_starts_and_extra_software_restart_are_refused(self):
        first,last=self.known()
        for lines in (first[:1]+first[-3:],first+['t/22/D/SystemRestart.c/175/^'],
                      first+['t/22/D/SystemPowerAMG4.c/461/^']):
            self.assertFalse(host.accepted(self.classify((lines,last))))

    def test_four_starts_and_short_stability_are_refused(self):
        first,last=self.known()
        self.assertFalse(host.accepted(self.classify((first,last+last))))
        self.assertFalse(host.accepted(self.classify(checks=11)))

    def test_changed_capture_is_refused(self):
        with self.assertRaises(ValueError):self.classify(corrupt=True)

    def test_frozen_classifier_still_refuses_three_starts(self):
        first,last=self.known()
        with patch.object(host.frozen,'classify',return_value={'kind':'UNEXPLAINED_STARTUP_SEQUENCE'}):
            self.assertFalse(host.accepted(self.classify((first,last))))

    def test_actual_archived_three_start_window_has_the_exact_standby_sequence(self):
        run=host.install.PRIVATE/'diagnostic-20261114T155118843552Z'
        record=json.loads((run/'postcheck-completion.json').read_text())
        self.assertFalse(host.frozen.accepted(host.frozen.classify(run,record)))
        self.assertEqual(host.classify(run,record)['kind'],host.KIND)


class Retirement(unittest.IsolatedAsyncioTestCase):
    async def test_failed_fresh_verification_never_promotes_the_failed_result(self):
        for fail in (True,False):
            with tempfile.TemporaryDirectory(dir=host.install.PRIVATE) as temporary:
                run=Path(temporary);(run/'result.json').write_bytes(b'preserved')
                record={'error':'old classifier stop'}
                async def retire(run,spec,record,persist):
                    if fail:raise RuntimeError('target differs')
                    record.update(stage_retirement_acknowledged=True,final_login_level='00')
                kernel=Mock(verify_and_retire=AsyncMock(side_effect=retire))
                with patch.object(host.completion,'completion_kernel',return_value=kernel):
                    code=await host.retire(run,record,{})
                self.assertEqual(code,1 if fail else 0)
                self.assertEqual((run/'result.json').read_bytes()==b'preserved',fail)


if __name__=='__main__':unittest.main(verbosity=2)
