"""Commit local JSON records despite brief Windows reader sharing conflicts.

Only the final local rename is retried. Callers never repeat a hardware action.
"""
import json
import os
from pathlib import Path
import tempfile
import time


def save(path, value):
    path = Path(path)
    descriptor, name = tempfile.mkstemp(prefix=path.name+'.', suffix='.pending', dir=path.parent)
    pending = Path(name)
    try:
        with os.fdopen(descriptor, 'w', encoding='utf-8', newline='\n') as stream:
            json.dump(value, stream, indent=2)
            stream.write('\n')
            stream.flush()
            os.fsync(stream.fileno())
        for attempt in range(6):
            try:
                pending.replace(path)
                return
            except PermissionError as error:
                if getattr(error, 'winerror', None) not in (5, 32, 33) or attempt == 5:
                    raise
                time.sleep(0.05 * (attempt+1))
    finally:
        if pending.exists():
            pending.unlink()
