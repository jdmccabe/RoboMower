"""Fixed offline pair identity. No key, signature creation, admission or device I/O."""
from hashlib import sha256
import json

import prepare_late_offer as candidate

MANIFEST = '2e1e290aa3eb4e55a5ae53b218f50c37fbe03cbfc8db2c684ec3d7babdba9ee3'
UPDATE = '2957d89e924616d8077d4da5530d08f385a6d7a60384ad261cb5e9d89908dcb7'
RESTORE = '5f3e591b6daca8cc0c7738d27b0d30adc3753b7f32ff262971676b1e013ee846'
OLD_BLOCKS = '2464f0885a5d02f63c05d09db093e523a720709eb70d7c3b2900a23f123eab29'
NEW_BLOCKS = '7aeb04adabf4d0c9a59219a3c73b3198bbe3cc4110368a8a9d049a60fac2efca'
require = candidate.require


def contract(mode, release_digest, files_digest, phases):
    """Pin a build's direction independently of the journal or any incoming job."""
    require(mode in ('diagnostic','restore'), 'Unknown late-offer direction')
    before,after = candidate.prior.TARGET_SHA,candidate.TARGET
    first,last = OLD_BLOCKS,NEW_BLOCKS
    payload,reverse = UPDATE,RESTORE
    if mode == 'restore':
        before,after = after,before
        first,last = last,first
        payload,reverse = reverse,payload
    return dict(mode=mode,manifest_sha256=MANIFEST,release_sha256=release_digest,
                payload='cxu-'+payload[:16]+'.bin',reverse='cxu-'+reverse[:16]+'.bin',
                files=files_digest,phases=phases,before_sha256=before,after_sha256=after,
                before_blocks=first,after_blocks=last)


def check_manifest(raw):
    require(sha256(raw).hexdigest() == MANIFEST, 'Unexpected late-offer manifest')
    doc = json.loads(raw)
    require(doc['status'] == 'OFFLINE_UNSIGNED_LATE_OFFER_ONLY', 'Unexpected pair state')
    return doc


def assets():
    doc = check_manifest((candidate.PAIR/'manifest.json').read_bytes())
    for name, digest in doc['source_sha256'].items():
        require(candidate.prior.digest(candidate.ROOT.parent/name) == digest, 'Pair source changed')
    images = (candidate.prior.TARGET_SHA, candidate.TARGET)
    result = {}
    for mode, digest in (('diagnostic', UPDATE), ('restore', RESTORE)):
        row = doc['packages'][mode]
        folder = candidate.PAIR/mode
        name = 'cxu-' + digest[:16] + '.bin'
        payload = (folder/name).read_bytes()
        before = (folder/'expected-before.bin').read_bytes()
        after = (folder/'target-full.bin').read_bytes()
        require(row['mode'] == mode and row['payload_filename'] == name
                and sha256(payload).hexdigest() == row['sha256'] == digest
                and len(payload) == 266240 and len(before) == len(after) == 2097152
                and (sha256(before).hexdigest(), sha256(after).hexdigest()) == images
                and (row['expected_before_sha256'], row['target_sha256']) == images
                and payload[4096:] == after[0x60000:0x80000]+after[0x1e0000:],
                'Wrong image, direction or worker payload')
        result[mode] = dict(name=name, payload=payload, before=before, after=after,
                            before_sha256=images[0], after_sha256=images[1])
        images = images[::-1]
    require(result['diagnostic']['before'] == candidate.CURRENT.read_bytes() == result['restore']['after']
            and result['diagnostic']['after'] == result['restore']['before'], 'Restore differs')
    return result
