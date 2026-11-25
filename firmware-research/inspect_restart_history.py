"""Offline reset-history evidence for the pinned Main 112.3 archive.

No transport, firmware patch, authentication or live command is implemented.
The native reset logger is destructive; do not use it as a read-only probe.
"""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import struct

from onboard_logger.inspect_bindings import (
    BASE, IMAGE_SHA, MODEL_SHA, RETURN, STACK, NativeFixture, load,
)
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import (
    UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1,
    UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_SP,
)
import startup_config_cycle

ROOT = Path(__file__).resolve().parent
RUN = ROOT / 'private/fota-flag-snapshot-20261114/diagnostic-20261114T191326874764Z'
RESULT_SHA = 'd09009ea38c763a19ea5e5ea3939a59e8532f81abc4f5c4f2405ba1ec90a6ac3'
BANK = 0x40002850
BANK_BYTES = 80
CSR = 0x40023874
BACKUP_WRITE_ACCESS = 0x420e0020
APPEND = 0x08003066
LOG_AND_CLEAR = 0x080427e4
GET_REASON = 0x0804286a
GET_COUNT = 0x08042906
COUNT_RAM = 0x20000002
NATIVE_LOG = 0x0803fa7c


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


class HistoryFixture(NativeFixture):
    """Real archived instructions; synthetic RTC/RCC/RAM and a captured logger."""
    def __init__(self, image, bank=bytes(BANK_BYTES), csr=0):
        if len(bank) != BANK_BYTES:
            raise ValueError('Exactly twenty RTC backup words are required')
        self.logs = []
        self.writes = []
        super().__init__(image)
        self.cpu.mem_map(0x40002000, 0x1000)
        self.cpu.mem_map(0x40023000, 0x1000)
        self.cpu.mem_map(0x420e0000, 0x1000)
        self.cpu.mem_write(BANK, bank)
        self.cpu.mem_write(BANK-4, b'left')
        self.cpu.mem_write(BANK+BANK_BYTES, b'next')
        self.cpu.mem_write(CSR, struct.pack('<I', csr))
        self.cpu.hook_add(UC_HOOK_CODE, self.audit)

    def write(self, cpu, access, address, size, value, data):
        pc = cpu.reg_read(UC_ARM_REG_PC)
        if STACK-1024 <= address and address+size <= STACK:
            return
        if BANK <= address and address+size <= BANK+BANK_BYTES:
            assert size == 4 and (address-BANK) % 4 == 0
            assert pc in (0x08003090, 0x080030a2, 0x080030b4,
                          0x080030c6, 0x0804285e), hex(pc)
        else:
            assert (address, size, value, pc) == (
                BACKUP_WRITE_ACCESS, 4, 1, 0x0800375c
            ), (hex(address), size, hex(value), hex(pc))
        self.writes.append((address, size, value, pc))

    def audit(self, cpu, address, size, data):
        if address == NATIVE_LOG:
            assert cpu.reg_read(UC_ARM_REG_R0) == 1
            filename = bytes(cpu.mem_read(cpu.reg_read(UC_ARM_REG_R1), 32)).split(b'\0')[0]
            fmt = bytes(cpu.mem_read(cpu.reg_read(UC_ARM_REG_R3), 16)).split(b'\0')[0]
            assert filename == b'SystemRestart.c' and fmt == b'^%d^%x'
            line = cpu.reg_read(UC_ARM_REG_R2)
            assert line in (133, 139, 145, 151)
            index, value = struct.unpack('<II', bytes(cpu.mem_read(cpu.reg_read(UC_ARM_REG_SP), 8)))
            self.logs.append({'ordinal': index, 'value': value, 'source_line': line})
            cpu.reg_write(UC_ARM_REG_PC, cpu.reg_read(UC_ARM_REG_LR))
            return
        assert address == RETURN or any(start <= address < end for start, end in (
            (APPEND, 0x080030d0), (0x08003758, 0x08003760),
            (LOG_AND_CLEAR, 0x08042868), (GET_REASON, 0x08042880),
            (GET_COUNT, 0x0804291a),
        )), hex(address)

    def call(self, address, *args):
        self.done = False
        result = super().call(address, *args)
        assert bytes(self.cpu.mem_read(BANK-4, 4)) == b'left'
        assert bytes(self.cpu.mem_read(BANK+BANK_BYTES, 4)) == b'next'
        return result

    def bank(self):
        return bytes(self.cpu.mem_read(BANK, BANK_BYTES))


def dispatch_evidence(image, model):
    # The Thumb literal for the 0x08042906 LDR is at aligned PC+0x58,
    # 0x08042960. The following pool word belongs to a different routine.
    assert struct.unpack_from('<I', image, 0x08042960-BASE)[0] == COUNT_RAM
    expected = {
        'GetRestartReason': (2, 0x0802b8c4, 0x081acbc6),
        'GetApplicationStartCount': (3, 0x0802b8d0, 0x081acbe6),
        'LogMCUResetFlagsStatus': (5, 0x0802b8e8, 0x081acbda),
    }
    found = {}
    for method in model['methods']:
        if method['family'] != 'SystemRestart' or method['command'] not in expected:
            continue
        command, record, handler = expected[method['command']]
        protocol = {p['key']: int(p['value']) for p in method['protocol']}
        assert protocol == {'msgType': 4562, 'subCmd': command}
        assert method['loginLevels'] == ['IAUTHENTICATION_LEVEL_ADVANCED']
        assert struct.unpack_from('<HHI', image, record-BASE) == (4562, command, handler | 1)
        found[method['command']] = {
            'operation': [4562, command], 'login_level': 'Advanced',
            'dispatch_record': hex(record), 'handler': hex(handler),
        }
    assert set(found) == set(expected)
    return found


def saved_startup():
    raw = (RUN/'result.json').read_bytes()
    if digest(raw) != RESULT_SHA:
        raise ValueError('Saved failed result changed; preserve the original evidence')
    record = json.loads(raw)
    classified = startup_config_cycle.classify(RUN, record)  # Verifies every gzip first.
    assert classified['kind'] == 'UNEXPLAINED_STARTUP_SEQUENCE'
    assert classified['reason'] == 'Missing ordered config_cycle_request'
    boots = []
    reset_entries = []
    files = []
    for entry in sorted(record['downloaded_logs'], key=lambda row: row['name']):
        content = (RUN/entry['name'].replace('/', '__')).read_bytes()
        files.append({key: entry[key] for key in ('name', 'bytes', 'sha256')})
        for number, line in enumerate(gzip.decompress(content).decode('utf-8', errors='replace').splitlines(), 1):
            if '/InstallerResult.c/109/' in line:
                boots.append({'file': entry['name'], 'line': number, 'clock': line.split('/')[0]})
            if any(f'/SystemRestart.c/{n}/' in line for n in (133, 139, 145, 151)):
                reset_entries.append({'file': entry['name'], 'line': number})
    assert len(boots) == 2
    return {
        'result_sha256': RESULT_SHA, 'closed_logs': files,
        'stable_version_checks': record['stable_version_checks'],
        'main_starts': boots, 'reset_history_log_entries': reset_entries,
        'classification': classified, 'startup_accepted': False,
        'interpretation': 'No reset-history entries were captured. The bank was not read; its contents and actual reset cause remain unknown. Missing log lines do not prove a particular reset cause.',
    }


def inspect():
    image, model = load()
    methods = dispatch_evidence(image, model)
    # Execute both routines in order. No CPU instructions are replaced; only the
    # native logger call is stubbed. Synthetic CSR bits are independent cases.
    examples = []
    for csr in (0, 0x02000000, 0x04000000, 0x08000000, 0x10000000,
                0x20000000, 0x40000000, 0x80000000, 0xfe000000):
        native = HistoryFixture(image, csr=csr)
        native.call(APPEND)
        encoded = ((csr >> 24) | 1) & 0xff
        assert native.bank() == bytes([encoded]) + bytes(79)
        assert struct.unpack('<I', bytes(native.cpu.mem_read(CSR, 4)))[0] == csr
        native.call(LOG_AND_CLEAR)
        assert native.bank() == bytes(80)
        assert native.logs == [{'ordinal': 0, 'value': encoded, 'source_line': 133}]
        examples.append({'synthetic_rcc_csr': hex(csr), 'saved_byte': hex(encoded)})
    return {
        'status': 'OFFLINE_NATIVE_RESET_HISTORY_SEMANTICS_VERIFIED_CAUSE_UNKNOWN',
        'hardware_contacted': False, 'image_changed': False,
        'archive_image_sha256': IMAGE_SHA, 'model_sha256': MODEL_SHA,
        'inspector_sha256': digest(Path(__file__).read_bytes()),
        'methods': methods,
        'native_findings': {
            'append_function': hex(APPEND), 'rcc_csr': hex(CSR),
            'bank_address': hex(BANK), 'bank_bytes': BANK_BYTES,
            'append_rule': 'First zero byte receives ((RCC_CSR >> 24) | 1); full history is not overwritten. This function does not clear RCC_CSR.',
            'log_and_clear_function': hex(LOG_AND_CLEAR),
            'log_rule': 'Logs nonzero bytes in address order, then clears all twenty words, including initially empty words. This is destructive.',
            'get_restart_reason_function': hex(GET_REASON),
            'get_restart_reason_rule': 'Returns 1 only when the halfword at RAM 0x20000000 equals 0xA5A5. It does not read RCC reset flags.',
            'application_start_count_function': hex(GET_COUNT),
            'application_start_count_ram': hex(COUNT_RAM),
            'application_start_count_rule': 'Returns the RAM halfword only when its neighboring halfword is its complement; otherwise returns 0. It is not a physical reset cause.',
            'synthetic_append_and_consume_examples': examples,
        },
        'saved_startup': saved_startup(),
        'limits': 'Exact archived instructions, synthetic registers/RAM, bounded execution and a logger stub. No live reset flags, privileged authentication, transport, startup reclassification, recovery, stage retirement or firmware acceptance.',
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    result = inspect()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('x', encoding='utf-8') as handle:
        json.dump(result, handle, indent=2)
        handle.write('\n')
    print(json.dumps({'status': result['status'], 'hardware_contacted': False,
                      'output': str(args.output)}))


if __name__ == '__main__':
    main()
