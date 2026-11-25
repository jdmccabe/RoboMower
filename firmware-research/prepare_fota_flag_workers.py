"""Unsigned fixed four-byte snapshot/restore pair; no signing or device access."""
import json

import prepare_fota_flag_snapshot as patch
import prepare_collector_read_workers as common

ROOT,OUTPUT,SECTORS=patch.ROOT,patch.OUTPUT,common.SECTORS
replace_once=common.replace_once
build=patch.package


def prepare():
    patch.PRIVATE.mkdir(exist_ok=False)
    OUTPUT.mkdir()
    manifest={'status':'UNSIGNED_FIXED_FOTA_BYTE_READ_PAIR','packages':{}}
    for mode in ('diagnostic','restore'):
        payload,metadata,before,target=build(mode)
        directory=OUTPUT/mode;directory.mkdir()
        (directory/metadata['payload_filename']).write_bytes(payload)
        (directory/'expected-before.bin').write_bytes(before)
        (directory/'target-full.bin').write_bytes(target)
        manifest['packages'][mode]=metadata
    (OUTPUT/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    return manifest


if __name__=='__main__':
    print(json.dumps({k:v['payload_filename'] for k,v in prepare()['packages'].items()}))
