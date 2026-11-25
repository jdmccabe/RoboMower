"""Recognize the pinned112.3 automatic-configuration power-cycle sequence.

Evidence is ordered by log sequence/file position, not the clock that resets
during the power cycle. Unknown or incomplete sequences remain unaccepted.
"""
import gzip
import hashlib
from pathlib import Path
import re

NAME=re.compile(r'LogMultiFile/debug_(\d+)\.log\.gzip\Z')
BOOT='/InstallerResult.c/109/'
CHAIN=(('auto_config','/SystemSettingsCore.c/949/^5'),
       ('config_cycle_request','/SystemSettingsCore.c/941/^'),
       ('power_cycle_request','/SystemPowerAMG4.c/461/^'),
       ('config_idle','/SystemSettingsCore.c/949/^0'),
       ('prepare_shutdown','/SystemPowerAMG4.c/1054/^5'),
       ('shutdown_countdown','/SystemPowerAMG4.c/1378/^'))

def classify(run,record):
    run=Path(run);events=[]
    files=record.get('downloaded_logs',[])
    if len(files)>20:raise ValueError('Startup log window exceeds bound')
    for entry in sorted(files,key=lambda x:int(NAME.fullmatch(x['name'])[1]) if NAME.fullmatch(x['name']) else -1):
        if not NAME.fullmatch(entry['name']):raise ValueError('Unexpected startup log path')
        content=(run/entry['name'].replace('/','__')).read_bytes()
        if len(content)!=entry['bytes'] or hashlib.sha256(content).hexdigest()!=entry['sha256']:
            raise ValueError('Startup log differs from captured bytes')
        text=gzip.decompress(content).decode('utf-8',errors='replace')
        for number,line in enumerate(text.splitlines(),1):events.append({'file':entry['name'],'line_number':number,'line':line})
    boots=[i for i,e in enumerate(events) if BOOT in e['line']]
    if record.get('stable_version_checks',0)<12:
        return {'kind':'UNEXPLAINED_STARTUP_SEQUENCE','reason':'Stable minute not established'}
    if len(boots)==1:
        return {'kind':'SINGLE_MAIN_START','evidence':[events[boots[0]]]}
    if len(boots)!=2:
        return {'kind':'UNEXPLAINED_STARTUP_SEQUENCE','reason':'Expected one or two captured Main starts','main_starts':len(boots)}
    position=boots[0];evidence=[events[position]]
    for kind,needle in CHAIN:
        def matches(line):
            if kind=='shutdown_countdown':
                return re.search(re.escape(needle)+r'[1-4]\Z',line) is not None
            return line.endswith(needle)
        found=next((i for i in range(position+1,boots[1]) if matches(events[i]['line'])),None)
        if found is None:
            return {'kind':'UNEXPLAINED_STARTUP_SEQUENCE','reason':'Missing ordered '+kind,'main_starts':2}
        evidence.append(dict(events[found],event=kind));position=found
    # A second independent software-restart request is not this known config cycle.
    if any('/SystemRestart.c/175/' in e['line'] for e in events[boots[0]+1:boots[1]]):
        return {'kind':'UNEXPLAINED_STARTUP_SEQUENCE','reason':'Additional software restart request inside the boot window'}
    evidence.append(events[boots[1]])
    return {'kind':'AUTO_CONFIG_THREE_SECOND_POWER_CYCLE','main_starts':2,
            'native_call':'SystemSettingsCore state5->0 calls0x0803EC44 withr0=3 at0x080530D0',
            'evidence':evidence}

def accepted(value):return value.get('kind') in ('SINGLE_MAIN_START','AUTO_CONFIG_THREE_SECOND_POWER_CYCLE')
