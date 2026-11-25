"""Keep terminal firmware-driver receipts immutable across later adapters."""
import json
from pathlib import Path

from record_json import save as atomic_save

TERMINAL = frozenset(('STOPPED_MATCHED_WIRELESS_WORKER_KEEP_POWER_NO_RETRY',
                      'SIGNED_WORKER_TARGET_WIRELESSLY_VERIFIED_OWN_STAGE_RETIRED'))


def save(path, value):
    path = Path(path)
    if path.name == 'result.json' and path.exists():
        previous = json.loads(path.read_bytes())
        if previous.get('status') in TERMINAL:
            if json.loads(json.dumps(value, allow_nan=False)) != previous:
                raise RuntimeError('Terminal install result is immutable; save a separate phase receipt')
            return
    atomic_save(path, value)
