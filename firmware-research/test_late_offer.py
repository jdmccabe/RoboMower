"""Offline Main 112.3 regression. All radio, lock contention and storage are modeled."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

import prepare_late_offer as release
from test_pull_timing import TimedLogger, BRIDGE, legacy
import test_http_native_workers as workers

ROOT = release.ROOT
PRIVATE = ROOT.parent/'app/private'
sys.path.insert(0,str(ROOT/'onboard_logger'))
import check_public_sources as gates
import check_fix_watch as fixes
import check_return_review as review


def offer(build, image, missed=(), first=15604, files=None, start=10000):
    vm=TimedLogger(build,image,files=files)
    vm.cycles=first
    vm.now=start
    vm.ready_manual()
    vm.net(0x01f20005,0)
    vm.control()
    for i in range(1,25):
        vm.put(BRIDGE+16,int(i in missed))
        assert vm.sample()==0 and not vm.work
        if vm.status()[6]==1:
            return vm,i
    raise AssertionError('No session within two rotations')


class LateOffer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not __debug__:
            raise RuntimeError('Assertions required')
        workers.PAIR=str(release.PAIR)
        cls.update,_,cls.old,cls.new=workers.sealed('diagnostic')
        cls.restore,_,before,after=workers.sealed('restore')
        assert before==cls.new and after==cls.old
        assert release.candidate(cls.old,release.prior.isolated('prepare_survey_logger').snapshots())[0]==cls.new

    def test_restore(self):
        for raw,before,expected in [(self.update,self.old,self.new),(self.restore,self.new,self.old)]:
            vm=workers.HttpFlashVM(raw,before)
            self.assertEqual(vm.run(),'reset')
            self.assertEqual(vm.erases,[0x1e0000])
            self.assertEqual(bytes(vm.cpu.mem_read(workers.FLASH,0x200000)),expected)

    def test_one_missed_slot_no_extra_open(self):
        for build,image,blocked in [(release.prior.BUILD,self.old,24),(release.BUILD,self.new,13)]:
            for missed,expected in [((),12),((12,),blocked),((12,13),24)]:
                vm,step=offer(build,image,missed,start=0xffffd000)
                self.assertEqual(step,expected)
                vm.sample()
                self.assertEqual(sum(row[0]=='open' for row in vm.calls),2) # warmup and one offer
                self.assertEqual(vm.status()[6],1)
                self.assertFalse(vm.work)

    def test_completed_attempt_and_yield_keep_cooldown(self):
        for demand in (False,True):
            vm,_=offer(release.BUILD,self.new)
            vm.net(0x01f20002,2)
            vm.control()
            if demand:
                vm.call_address(0x08070718,legacy.BACKEND,123,456)
                vm.control()
            vm.net(0x01f20004 if demand else 0x01f20005,0)
            vm.control()
            self.assertEqual(vm.owners(),(0,0,0))
            vm.sample()
            self.assertEqual(vm.status()[6],0)
            self.assertEqual(sum(row[0]=='open' for row in vm.calls),2)

    def test_telemetry_never_supplies_stop_release_or_freshness(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'private') as folder:
            arm=gates.build(Path(folder),release.TOOLS,source='return_review.c',entry='rml_return_review')
            # Deliberately optimistic simulated controls, then remove just
            # one prerequisite. No transport result ever supplies these bits.
            self.assertEqual(review.decision(arm,review.clear()),review.DUE)
            for missing in (1,2,16,32,64,128,256,1024):
                window=review.clear()
                window[-1][3] &= ~missing
                self.assertEqual(review.decision(arm,window),review.HOLD)
            self.assertEqual(review.decision(arm,review.clear(),now=2251),review.HOLD)
            for code in (0,161):
                window=review.clear()
                window[-1][4]=code
                window[-1][5]=0 if code else 4  # explicit STOP, even with error 0
                self.assertEqual(review.decision(arm,window),review.HOLD)

    def test_saved_fault_and_stop_remain_diagnostic_only(self):
        specs=gates.schema('start_requirements_schema.json',gates.START)
        methods=[next(r for r in specs['methods'] if r['name']==name) for name in gates.GATES]
        gates.audit(methods,specs['metadata_sha256'])
        with tempfile.TemporaryDirectory(dir=ROOT/'private') as folder, closing(sqlite3.connect(
                (PRIVATE/'onboard/received.sqlite3').as_uri()+'?mode=ro',uri=True)) as db:
            arm=gates.build(Path(folder),release.TOOLS,source='fix_watch.c',entry='rml_fix_issues')
            (device,serial),=db.execute('SELECT device,serial FROM collector_devices')
            # Archived service observation only. Never query the restricted
            # physical input on a public link or splice it into another boot.
            path=ROOT/'private/restart-analysis-20261024/recovery-gates-20261102T043314504587Z/result.json'
            held=json.loads(path.read_bytes())
            self.assertTrue(held['identity_verified'])
            self.assertEqual(held['model_sha256'],specs['metadata_sha256'])
            saved={q['family']+'.'+q['command']:q for q in held['queries']}
            switch=saved['StopButton.GetStatus']
            self.assertEqual((switch['operation'],switch['result'],switch['values']['status']['value']),
                             ([4464,0],0,False))
            bits=[]
            for spec in methods:
                bits.extend(gates.fields(dict(saved[spec['name']],name=spec['name']),spec))
            self.assertEqual(gates.observe(arm,bits),781)
            for cycle,code,at in [(15616,161,'04:03'),(713,0,'06:10')]:
                (raw,),=db.execute('SELECT f.raw FROM collector_samples s JOIN collector_files f '
                    'ON f.device=s.device AND f.digest=s.file_digest WHERE s.device=? AND s.cycle=? '
                    'AND s.received_at LIKE ?',(device,cycle,'2026-12-29T'+at+'%'))
                if code:
                    doc,=[d for f in (PRIVATE/'diagnostics/station-161').glob('native-*.json')
                          if (d:=json.loads(f.read_bytes()))['started'].startswith('2026-12-29T04:02')]
                    self.assertTrue(doc['closed'] and doc['complete'] and doc['identity_verified'])
                    self.assertEqual(doc['version'],specs['version'])
                    self.assertEqual([r['values']['errorCode']['value'] for r in doc['queries']
                                      if r['name']=='MowerApp.GetError'],[161]*8)
                else:
                    f,=(PRIVATE/'start-requirements/captures').glob('*20261229T060923*')
                    doc=json.loads(f.read_bytes())
                    self.assertTrue(doc['identity_verified'])
                    self.assertEqual(doc['schema_sha256'],gates.START)
                    self.assertEqual(doc['identity']['serial_number'],serial)
                bits=[]
                for spec in methods:
                    query,=[q for q in doc['queries'] if q['name']==spec['name']]
                    bits.extend(gates.fields(query,spec))
                self.assertTrue(all(type(x) is bool for x in bits))
                mask=gates.observe(arm,bits)
                self.assertTrue(mask & 1) # no independent physical clearance
                self.assertEqual(bool(mask & 4),code==0)
                self.assertTrue(gates.observe(arm,bits[:-1]) & 2)
                vm,step=offer(release.BUILD,self.new,(12,),first=cycle-cycle%12+4,files={10:raw})
                self.assertEqual(step,13)
                vm.net(0x01f20002,2)
                vm.control()
                store=legacy.CollectorStore(Path(folder)/f'{cycle}.sqlite3')
                peer=legacy.NativePeer(self.new,vm.rpc)
                result=legacy._deliver_retained_backlog(legacy.FramedObservedDataLink(peer),legacy.SERIAL,
                    self.new,store,{legacy.DEVICE:legacy.CollectorProfile(legacy.MID,legacy.SERIAL,legacy.KEY)})
                self.assertEqual(result['new_samples'],12)
                self.assertEqual(max(vm.calls_per_get),1)
                with store.connect() as replay:
                    self.assertEqual(replay.execute('SELECT raw FROM collector_files').fetchone(),(raw,))
                    rows=replay.execute('SELECT cycle,payload FROM collector_samples ORDER BY cycle').fetchall()
                frames=[fixes.sample(r) for r in rows]
                self.assertTrue(all(r[11]==code for r in frames))
                for i in range(2,len(frames)):
                    issues=fixes.check(arm,frames[i-2:i+1])
                    for reason in (fixes.TIME,fixes.INTERLOCK,fixes.BOUNDARY,fixes.UNKNOWN):
                        self.assertTrue(issues & reason)
                    self.assertEqual(bool(issues & fixes.FAULT),bool(code))
                print('cycle',cycle,'gate mask',mask,'file exact',len(raw),'bytes')


if __name__=='__main__':
    unittest.main()
