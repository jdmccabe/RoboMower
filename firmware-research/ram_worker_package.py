"""Immutable two-package qualification for the first wireless flash trial."""
import hashlib
import json
from pathlib import Path
import struct
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from wifi_file_probe import require

ROOT = Path(__file__).resolve().parent
PRIVATE = ROOT / 'private/owner-updater-20261024'
PREPARED = PRIVATE / 'flash-worker-preparation-20261025T040148660063Z'
BASE = 'e596b2418cf3bd6f458d2107cbbbcae581d1b81496c8f17a1fcba136d85c7d29'
DIAG = 'fede8401c58599807e737e96f120284b983502beabe2fb2affc367aeed42c3a6'
PUBLIC = '5747bb2fcb566f516684877bfc72d8a2a209936cb353862942ea0699739d0290'
SPECS = {
    'diagnostic': ('cxu-9ca3895de420ce7d.bin', 'cd039496daf1d4d2b8cb19b971f5bd6d544a158ff18b03de49094e73cd6bc3d0', BASE, DIAG),
    'restore': ('cxu-aec4623d39abb64f.bin', '54f72e069715fbc470b152537bed1b74bca7f44614617d0b31cd8a9c22c43216', DIAG, BASE),
}

def sha(data): return hashlib.sha256(data).hexdigest()

def bundle(mode, signed=True):
    require(mode in SPECS, 'Only the fixed diagnostic or restore package is allowed')
    name, digest, before, after = SPECS[mode]
    directory = PREPARED / mode
    payload = (directory / name).read_bytes()
    target = (directory / 'target-full.bin').read_bytes()
    baseline = (directory / 'baseline-full.bin').read_bytes()
    require(len(payload) == 266240 and sha(payload) == digest
            and len(target) == len(baseline) == 0x200000
            and sha(target) == after and sha(baseline) == BASE, 'Fixed worker/image bytes differ')
    # These exact sector bytes are what the RAM worker writes.
    require(payload[0x1000:] == target[0x40000:0x60000] + target[0x1e0000:], 'Worker afterimages differ')
    files = {name: payload}
    if signed:
        signature = (directory / name).with_suffix('.sig').read_bytes()
        public = (PRIVATE / 'auth-artifacts/owner-public-key.der').read_bytes()
        require(len(signature) == 256 and sha(public) == PUBLIC, 'Owner signing identity differs')
        serialization.load_der_public_key(public).verify(signature, payload, padding.PKCS1v15(), hashes.SHA256())
        files[Path(name).with_suffix('.sig').name] = signature
    first = struct.pack('<5I', 1, len(payload), sum(payload) & 0xffffffff, 0, 24)
    return dict(mode=mode, name=name, files=files, payload=payload,
                before_sha=before, after_sha=after, target=target,
                before=baseline if mode == 'diagnostic' else (PREPARED / 'diagnostic/target-full.bin').read_bytes(),
                header=first + struct.pack('<I', sum(first)))

def validate_preparation():
    # Keep the explicit emergency restore usable independently of this host.
    import ram_worker_pico_restore_host as recovery
    recovery.validate_preparation()
    plan = json.loads((PRIVATE / 'ram-flash-trial-plan.json').read_text())
    require(plan['status'] == 'OFFLINE_QUALIFIED_FIRST_WIRELESS_DIAGNOSTIC_AND_RESTORE', 'Unqualified trial plan')
    for name, expected in plan['sources'].items():
        require(sha((ROOT / name).read_bytes()) == expected, 'Prepared trial source changed: ' + name)
    for name, expected in plan['proofs'].items():
        require(sha((PRIVATE / name).read_bytes()) == expected, 'Prepared trial proof changed: ' + name)
    for mode in SPECS: bundle(mode)
    return plan
