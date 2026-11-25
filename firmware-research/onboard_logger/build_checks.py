"""Offline host/ARM builds only. No mower, signing, image patch or network access."""
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parent
OUT=ROOT.parent/'private/onboard-logging-20261103'/datetime.now(timezone.utc).strftime('build-%Y%m%dT%H%M%S%fZ')

def run(args):
    result=subprocess.run(args,capture_output=True,text=True,timeout=30,cwd=ROOT)
    if result.returncode:raise RuntimeError('Command failed: '+args[0]+'\n'+result.stdout+result.stderr)
    return result.stdout

def main():
    OUT.mkdir(parents=True,exist_ok=False)
    sys.path.insert(0,str(ROOT.parents[1]))
    from app.server.onboard_protocol import SCHEMA
    schema=OUT/'schema-fixture.h'
    schema.write_text('#define RML_SCHEMA_BYTES {'+','.join(str(x) for x in SCHEMA)+'}\n')
    common=['-std=c11','-Wall','-Wextra','-Werror','-Wconversion','-Wshadow']
    run(['gcc',*common,'-O1','-g','-fsanitize=address,undefined','-fno-omit-frame-pointer','logger.c','test_logger.c','-o',str(OUT/'host-checks')])
    result=subprocess.run([str(OUT/'host-checks'),str(OUT/'golden-record.bin')],capture_output=True,text=True,timeout=15)
    (OUT/'host-checks.log').write_text(result.stdout+result.stderr)
    if result.returncode:
        print(json.dumps({'status':'HOST_CHECK_FAILED','output':str(OUT),'log':(result.stdout+result.stderr)[-1800:]}));return 1
    run(['gcc',*common,'-O1','-g','-fsanitize=address,undefined','-fno-omit-frame-pointer','-include',str(schema),'logger.c','journal.c','test_journal.c','-o',str(OUT/'host-journal')])
    journal=subprocess.run([str(OUT/'host-journal'),str(OUT/'golden-segment.bin')],capture_output=True,text=True,timeout=15)
    (OUT/'host-journal.log').write_text(journal.stdout+journal.stderr)
    if journal.returncode:
        print(json.dumps({'status':'HOST_JOURNAL_FAILED','output':str(OUT),'log':(journal.stdout+journal.stderr)[-1800:]}));return 1
    components = ('logger', 'journal', 'upload', 'sha256', 'wifi_rom', 'wifi_uart')
    for name in components:
        run(['arm-none-eabi-gcc',*common,'-Os','-mcpu=cortex-m4','-mthumb','-mfloat-abi=soft','-ffreestanding','-fno-builtin','-fno-tree-loop-distribute-patterns','-fstack-usage','-c',name+'.c','-o',str(OUT/(name+'.o'))])
    run(['arm-none-eabi-gcc','-mcpu=cortex-m4','-mthumb','-mfloat-abi=soft','-nostdlib','-Wl,-Ttext=0x081e0000,-e,rml_init','-o',str(OUT/'logger.elf'),*(str(OUT/(name+'.o')) for name in components)])
    # Include literal strings as well as instructions. The journal validates
    # magic through .rodata pointers; a text-only fixture cannot execute it.
    run(['arm-none-eabi-objcopy','-O','binary','--only-section=.text','--only-section=.rodata',str(OUT/'logger.elf'),str(OUT/'core-flash.bin')])
    sections={parts[0]:int(parts[1]) for line in run(['arm-none-eabi-size','-A',str(OUT/'logger.elf')]).splitlines() if len(parts:=line.split())==3 and parts[0].startswith('.')}
    if sections.get('.bss',0) or sections.get('.data',0):raise RuntimeError('Standalone model does not initialize .data/.bss; review the fixture first.')
    symbols={parts[2]:int(parts[0],16) for line in run(['arm-none-eabi-nm','--defined-only',str(OUT/'logger.elf')]).splitlines() if len(parts:=line.split())==3 and parts[1].lower()=='t'}
    (OUT/'symbols.json').write_text(json.dumps(symbols,indent=2)+'\n')
    manifest={'status':'PORTABLE_LOGGER_CORE_HOST_CHECKED_ARM_BUILT_NOT_INSTALLED','host_result':result.stdout.strip(),
        'journal_result':journal.stdout.strip(),'host_compiler':run(['gcc','--version']).splitlines()[0],'target_compiler':run(['arm-none-eabi-gcc','--version']).splitlines()[0],
        'arm_flash_bytes':(OUT/'core-flash.bin').stat().st_size,'arm_sections':sections,'model_link_address':'0x081e0000; standalone test location, no image is patched',
        'source_sha256':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in [*[ROOT/name for name in ('logger.h','logger.c','journal.h','journal.c','upload.h','upload.c','sha256.c','wifi_rom.h','wifi_rom.c','wifi_uart.h','wifi_uart.c','test_logger.c','test_journal.c','build_checks.py')],ROOT.parents[1]/'app/server/onboard_protocol.py']},
        'limits':'Offline ring, segment scanner, upload framing and ACK checks. Scheduled sensing, native durable file I/O and network integration remain to be qualified.'}
    (OUT/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n');print(json.dumps({**manifest,'output':str(OUT)}));return 0

if __name__=='__main__':raise SystemExit(main())
