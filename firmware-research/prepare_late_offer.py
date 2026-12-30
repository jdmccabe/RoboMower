"""Offline only. Build one bounded second slot for a missed logger offer."""
import json
import sys
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

import pull_logger_package as prior

ROOT = prior.ROOT
TOOLS = ROOT/'private/native-delivery-20261121/dependencies/arm-gnu-14.3/bin'
OUTPUT = ROOT/'private/station-161/late-offer-01'
BUILD, PAIR = OUTPUT/'build', OUTPUT/'pair'
CURRENT = ROOT.parent/'app/private/onboard'/('native-framed-image-'+prior.TARGET_SHA+'.bin')
CLIENT = '54d1a51ac5da3bc0102e237c339d2fd2ce80a3e8eac09968ff5677feac058165'
TARGET = 'f2a48a026fcf20e8fdeeb22b8fbbcd789f673a417b7f9ce57113ed9a0eab4bb0'
require = prior.require


def compile_client():
    sys.path.insert(0, str(ROOT/'onboard_logger'))
    import build_native_log_pull as pull
    original = pull.TICK
    source = original.read_text('ascii')
    require(source.count('cycle%12u==4u') == 1, 'Schedule changed')
    with TemporaryDirectory(dir=OUTPUT) as temp:
        # Unsigned subtraction admits slots 4 and 5 only. A real attempt
        # resets started, so the 25 s minimum suppresses a second open.
        try:
            pull.TICK = Path(temp)/'offer.inc'
            pull.TICK.write_text(source.replace('cycle%12u==4u','cycle%12u-4u<=1u'),encoding='ascii')
            meta = pull.build(BUILD, TOOLS)
        finally:
            pull.TICK = original
    require(meta['sha256']==CLIENT, 'Unexpected ARM client')
    meta['generated_offer_sha256'] = meta['source_sha256'].pop('offer.inc')
    meta['source_sha256'][original.name] = prior.digest(original)
    meta['schedule'] = 'Slot 4 or 5 of 12, unchanged cooldown and fallback'
    (BUILD/'manifest.json').write_text(json.dumps(meta,indent=2)+'\n')


def candidate(current, records):
    require(sha256(current).hexdigest()==prior.TARGET_SHA, 'Current timing release required')
    old, a = prior.framed.artifact(prior.BUILD)
    new, b = prior.framed.artifact(BUILD)
    require(a['sha256']==prior.BUILD_SHA and b['sha256']==CLIENT and len(old)==len(new),
            'Logger build mismatch')
    start = a['symbols']['rmlt_tick']-a['flash']
    end = a['symbols']['rmld_context_bytes']-a['flash']
    require((start,end)==(2780,2980) and old[:start]==new[:start] and old[end:]==new[end:],
            'Change outside maintenance tick')
    # Use the existing offline image builder and compare against the entire
    # installed image. All native code, integration points and settings match.
    base, _ = prior.framed.candidate(prior.framed.BASELINE.read_bytes(), BUILD)
    cadence = prior.isolated('prepare_survey_logger')
    cadence.CURRENT_SHA = sha256(base).hexdigest()
    target, _ = cadence.build(base, records)
    differences = [i for i,(x,y) in enumerate(zip(current,target,strict=True)) if x!=y]
    offset = a['flash']-prior.framed.FLASH
    require(sha256(target).hexdigest()==TARGET and len(differences)==49 and
            all(offset+start<=i<offset+end or 0x1fff08<=i<0x1fff10 for i in differences),
            'Full image differs outside reviewed scope')
    return target,dict(before_sha256=prior.TARGET_SHA,after_sha256=TARGET,
                       changed_offsets=differences,hardware_contacted=False)


if __name__=='__main__':
    OUTPUT.mkdir(exist_ok=False)
    compile_client()
    writer = prior.isolated('prepare_survey_logger')
    writer.CURRENT, writer.build = CURRENT, candidate
    manifest = writer.prepare_pair(PAIR)
    manifest['status'] = 'OFFLINE_UNSIGNED_LATE_OFFER_ONLY'
    for f in (Path(__file__), BUILD/'manifest.json', ROOT/'onboard_logger/pull_tick.inc',
              ROOT/'onboard_logger/build_native_log_pull.py', ROOT/'prepare_http_native.py'):
        manifest['source_sha256'][f.resolve().relative_to(ROOT.parent).as_posix()] = prior.digest(f)
    (PAIR/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    print(manifest['status'],TARGET,'restore',prior.TARGET_SHA)
