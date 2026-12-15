"""Execute the survey logger instructions with mocked native device boundaries."""
import struct
import unittest

import prepare_survey_logger as survey
from survey_cadence import SURVEY
import test_logging_collector as fixtures
from test_collector_record_v2 import ProductionRoute


class RuntimeMaintenance(fixtures.Maintenance):
    def write(self,cpu,access,address,size,value,user):
        if address==fixtures.patch.CONTEXT+0x348:
            assert size==4 and value==2500
            return
        return super().write(cpu,access,address,size,value,user)


class SurveyLoggerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.before = survey.CURRENT.read_bytes()
        cls.records = survey.snapshots()
        cls.image, cls.proof = survey.build(cls.before, cls.records)
        cls.group = bytearray(fixtures.group_and_records()[0])
        for index, record in enumerate(cls.records):
            start = fixtures.settings.offset(index)
            cls.group[start:start+84] = record

    def test_firmware_footer_scope_and_identity(self):
        fixtures.patch.native.check_footer(self.image)
        self.assertEqual(self.before[:0x1e0000], self.image[:0x1e0000])
        with self.assertRaises(ValueError):
            survey.build(self.image, self.records)

    def test_runtime_timing_and_exact_firmware_restore(self):
        for image, expected in ((self.image,2500),(self.before,5000)):
            vm=RuntimeMaintenance(image,12)
            self.assertEqual(vm.request()[0],0)
            self.assertEqual(struct.unpack('<I',vm.cpu.mem_read(fixtures.patch.CONTEXT+0x348,4))[0],expected)
            vm.cpu.reg_write(fixtures.arm.UC_ARM_REG_R5,fixtures.patch.CONTEXT)
            vm.cpu.emu_start(0x080b79a1,0x080b79a4,count=1)
            self.assertEqual(vm.cpu.reg_read(fixtures.arm.UC_ARM_REG_R1),expected)
        self.assertEqual(self.image[survey.DATA:survey.DATA_END],self.before[survey.DATA:survey.DATA_END])

    def test_wrong_owned_profile_refuses_before_timing_write(self):
        for offset in (4,0,0x88,0xd4,0x1a4,0x274,0x341,0x342,0x343,0x344,0x34c,0x350):
            vm=RuntimeMaintenance(self.image,12)
            address=fixtures.patch.CONTEXT+offset
            value=vm.cpu.mem_read(address,1)[0]
            vm.cpu.mem_write(address,bytes([value^1]))
            self.assertEqual(vm.request()[0],1)
            self.assertEqual(struct.unpack('<I',vm.cpu.mem_read(fixtures.patch.CONTEXT+0x348,4))[0],5000)

    def test_maintenance_accepts_only_qualified_intervals(self):
        for interval, expected in ((5000,0), (2500,0), (1000,1), (2501,1)):
            vm = RuntimeMaintenance(self.image, 12)
            vm.cpu.mem_write(fixtures.patch.CONTEXT+0x348, struct.pack('<I', interval))
            self.assertEqual(vm.request()[0], expected)


if __name__ == '__main__':
    unittest.main()
