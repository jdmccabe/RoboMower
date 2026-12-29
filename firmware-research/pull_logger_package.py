"""Offline, exact 2.5 s survey image to pull-only delivery and back."""
import json
from hashlib import sha256
from pathlib import Path
import prepare_http_native as framed
import survey_logger_package as survey

ROOT = survey.ROOT
PRIVATE = ROOT / 'private/station-161'
BUILD = PRIVATE / 'pull-01'
PAIR = PRIVATE / 'pair-01'
INSTALL_BEFORE_SHA = survey.TARGET_SHA
INSTALL_BEFORE = ROOT.parent / 'app/private/onboard' / ('native-framed-image-' + INSTALL_BEFORE_SHA + '.bin')
BUILD_SHA = '1ce443b2cce4bbd57537ff957250e08746306289d577e8cbe900a92f5626e9f8'
TARGET_SHA = 'f91949a140baca9106719f80a1e3ac6a962cbf33f7f11366eae763848453172c'
SECTORS, require, digest, isolated = survey.SECTORS, survey.require, survey.digest, survey.isolated


def candidate(current, records):
    require(sha256(current).hexdigest() == INSTALL_BEFORE_SHA, 'Expected verified survey image')
    blob, metadata = framed.artifact(BUILD)
    require(metadata['sha256'] == BUILD_SHA, 'Wrong pull client')
    base, _ = framed.candidate(framed.BASELINE.read_bytes(), BUILD)
    # The survey change is orthogonal to the client build. Reuse the fixed
    # cadence implementation on the new framed image, then compare every byte.
    cadence = isolated('prepare_survey_logger')
    cadence.CURRENT_SHA = sha256(base).hexdigest()
    target, _ = cadence.build(base, records)
    require(sha256(target).hexdigest() == TARGET_SHA, 'Unexpected survey/client combination')
    start = framed.LOW - framed.FLASH
    end = start + len(blob)
    require(target[start:end] == blob and target[:start] == current[:start]
            and target[end:0x1fff08] == current[end:0x1fff08] and target[0x1fff10:] == current[0x1fff10:],
            'Changes outside logger and two checksums')
    return target, dict(before_sha256=INSTALL_BEFORE_SHA, after_sha256=TARGET_SHA,
                        changed_bytes=sum(a != b for a, b in zip(current, target)),
                        build_sha256=BUILD_SHA, hardware_contacted=False)


def prepare():
    writer = isolated('prepare_survey_logger')
    writer.CURRENT = INSTALL_BEFORE
    writer.build = candidate
    manifest = writer.prepare_pair(PAIR)
    manifest['status'] = 'UNSIGNED_PULL_LOGGER_PAIR_REQUIRES_QUALIFICATION'
    for path in (Path(__file__), ROOT/'prepare_http_native.py', ROOT/'survey_logger_package.py', BUILD/'manifest.json'):
        manifest['source_sha256'][path.resolve().relative_to(ROOT.parent).as_posix()] = digest(path)
    (PAIR/'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    return manifest


def assets(mode):
    reader = isolated('survey_logger_package')
    reader.PRIVATE, reader.PAIR = PRIVATE, PAIR
    reader.INSTALL_BEFORE, reader.INSTALL_BEFORE_SHA = INSTALL_BEFORE, INSTALL_BEFORE_SHA
    reader.TARGET_SHA = TARGET_SHA
    reader.build = isolated('prepare_survey_logger')
    reader.build.build = candidate
    return reader.assets(mode)


if __name__ == '__main__':
    print(prepare()['image'])
    for direction in ('diagnostic', 'restore'):
        print(direction, assets(direction)['after_sha256'])
