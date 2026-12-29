"""Offline cross-clock regression checks using synthetic rows."""
import unittest

from check_pull_timing import analyze


class TimingChecks(unittest.TestCase):
    def setUp(self):
        self.samples = [dict(complete=True, boot_identity=3, cycle=i, ms_raw=ms, st_raw=100+ms//1000,
                             readings=dict(maintenance=dict(flags=3 if i==0 else 0),
                                           motion=dict(speed_mm_s=0), blade=dict(measured_rpm=0),
                                           error=dict(value=0))) for i,ms in enumerate([0,2534,5068,7602,10580])]
        self.logs = [(99,1,'Can.c','445',[]), (107,2,'Can.c','445',[]),
                     (108,3,'PositionFusion.c','564',['','0.480000','8082','7602']),
                     (109,4,'BoundarySupervisorHirep.c','409',[]), (111,5,'Can.c','445',[])]

    def test_detects_a_shifted_delay_outside_old_slot(self):
        result = analyze(self.samples,self.logs)
        self.assertEqual(result['late_after_slot'], {4:1})
        self.assertEqual(result['can_overflows'], 1)
        self.assertEqual(result['boundary_late'], 1)
        self.assertEqual(result['longest_fusion_gap_ms'], 480)

    def test_rejects_missing_samples_partial_debug_logs_and_boot_changes(self):
        with self.assertRaises(ValueError):
            analyze(self.samples,self.logs[:-1])
        with self.assertRaises(ValueError):
            analyze(self.samples[:2]+self.samples[3:],self.logs)
        with self.assertRaises(ValueError):
            analyze(self.samples,self.logs[::-1])
        self.samples[-1]['boot_identity'] = 4
        with self.assertRaises(ValueError):
            analyze(self.samples,self.logs)
