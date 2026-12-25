"""Isolated, bounded CPU worker. Only packed leg data enters via stdin."""
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.append(str(HERE.parent/'tools/firmware-analysis-deps'))
import unicorn as uc
from unicorn import arm_const as arm

FLASH, RETURN = 0x100000, 0x10fffe
STATE, INPUT, OUTPUT, STACK = 0x20000000, 0x20004000, 0x20006000, 0x20010000


def run(raw, order=False):
    mode = 'order' if order is True else order or 'entry'
    stride,header,result = {'entry':(36,0,96),'grip':(10,0,4),
                            'rank':(28,12,28),'order':(20,8,20)}[mode]
    point, raw = raw[:header],raw[header:]
    if not 0 < len(raw) <= 120000*stride or len(raw)%stride:
        raise ValueError('Invalid simulation input')
    info = json.loads((ROOT/'app/private/simulation/core.json').read_text(encoding='utf-8'))
    logger = HERE.parent/'onboard_logger'
    paths = [HERE/'pattern.c', logger/'logger.c', logger/'logger.h',HERE.parent/'routing/route.c',HERE.parent/'routing/route.h']
    if [hashlib.sha256(p.read_bytes()).hexdigest() for p in paths] != info['sources']:
        raise ValueError('Stale simulator build')
    cpu = uc.Uc(uc.UC_ARCH_ARM, uc.UC_MODE_THUMB | uc.UC_MODE_MCLASS)
    cpu.ctl_set_cpu_model(arm.UC_CPU_ARM_CORTEX_M4)
    cpu.mem_map(FLASH, 65536, uc.UC_PROT_READ | uc.UC_PROT_EXEC)
    cpu.mem_write(FLASH, bytes.fromhex(info['code']))
    cpu.mem_map(STATE, 65536, uc.UC_PROT_READ | uc.UC_PROT_WRITE)
    if header: cpu.mem_write(STATE,point)
    for i in range(0,len(raw),128*stride):
        batch = raw[i:i+128*stride]
        n = len(batch)//stride
        cpu.mem_write(INPUT, batch)
        for reg, value in ((arm.UC_ARM_REG_SP,STACK),(arm.UC_ARM_REG_LR,RETURN|1),
                           (arm.UC_ARM_REG_R0,STATE),(arm.UC_ARM_REG_R1,INPUT),
                           (arm.UC_ARM_REG_R2,n),(arm.UC_ARM_REG_R3,OUTPUT)):
            cpu.reg_write(reg,value)
        cpu.emu_start(info[mode]|1, RETURN, timeout=1500000, count=7500000)
        if cpu.reg_read(arm.UC_ARM_REG_PC)!=RETURN or cpu.reg_read(arm.UC_ARM_REG_R0)!=n:
            raise ValueError('ARM simulation exceeded its limits')
        yield cpu.mem_read(INPUT if header else OUTPUT,n*result)


if __name__ == '__main__':
    mode = {():'entry',('--rank',):'rank',('--order',):'order',('--grip',):'grip'}[tuple(sys.argv[1:])]
    for records in run(sys.stdin.buffer.read(120000*36+1),mode):
        sys.stdout.buffer.write(records)
