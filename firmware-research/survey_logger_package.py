"""Immutable survey update and exact current-firmware restore; offline access."""
import importlib.util
import json
from pathlib import Path
from hashlib import sha256
import prepare_survey_logger as build

ROOT=build.ROOT
PRIVATE=ROOT/'private/survey-20261214/revision-02'
PAIR=PRIVATE/'pair-01'
INSTALL_BEFORE=build.CURRENT
INSTALL_BEFORE_SHA=build.CURRENT_SHA
TARGET_SHA='7d34778d34cc34cbae7acfe0b8ece7b03e2efa161474bea93d6bedd43f22ac61'
SECTORS=((7,0x60000),(23,0x1e0000))
require=build.require


def digest(path):return sha256(Path(path).read_bytes()).hexdigest()


def isolated(name):
    path=ROOT/(name+'.py')
    spec=importlib.util.spec_from_file_location('_survey_'+name,path)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def assets(mode):
    require(mode in ('diagnostic','restore'),'Fixed survey update or exact restore only')
    manifest=json.loads((PAIR/'manifest.json').read_bytes())
    for name,expected in manifest['source_sha256'].items():
        require(digest(ROOT.parent/name)==expected,'Pair source drifted')
    current=INSTALL_BEFORE.read_bytes()
    target,_=build.build(current,build.snapshots())
    require(sha256(current).hexdigest()==INSTALL_BEFORE_SHA and sha256(target).hexdigest()==TARGET_SHA,'Candidate differs')
    before,after=(current,target) if mode=='diagnostic' else (target,current)
    row=manifest['packages'][mode]
    folder=PAIR/mode
    raw=(folder/row['payload_filename']).read_bytes()
    require(len(raw)==266240 and sha256(raw).hexdigest()==row['sha256'],'Package changed')
    require(raw[4096:]==after[0x60000:0x80000]+after[0x1e0000:],'Payload sectors changed')
    require((folder/'expected-before.bin').read_bytes()==before and (folder/'target-full.bin').read_bytes()==after,'Pair images changed')
    return dict(name=row['payload_filename'],payload=raw,before=before,after=after,
                before_sha256=sha256(before).hexdigest(),after_sha256=sha256(after).hexdigest())
