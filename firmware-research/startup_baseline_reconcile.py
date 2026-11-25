"""Reconcile only identical repeated entries older than the native boot window.

The raw failed snapshot stays intact. This does not claim an atomic listing or
change any candidate at/after the before-restart native log sequence. Conflicting
metadata, repeated recent files and unbounded inputs remain unaccepted.
"""
from copy import deepcopy

from startup_config_cycle import NAME


def reconcile(rows, before_sequence):
    if type(rows) is not list or not 0 < len(rows) <= 256 or type(before_sequence) is not int:
        raise ValueError('Bounded native baseline and sequence required')
    by_path, result, removed = {}, [], []
    for row in rows:
        if type(row) is not dict or set(row) != {'size', 'crc32', 'type', 'created', 'modified', 'path'}:
            raise ValueError('Exact native listing fields required')
        path = row['path']
        if type(path) is not str or not path.startswith('LogMultiFile/'):
            raise ValueError('Only the fixed native log directory')
        if any(type(row[key]) is not int or not 0 <= row[key] <= 0xffffffff for key in row if key != 'path'):
            raise ValueError('Native unsigned metadata required')
        if path in by_path:
            match = NAME.fullmatch(path)
            if row != by_path[path] or match is None or int(match[1]) >= before_sequence:
                raise ValueError('Conflicting or current-window duplicate; preserve state')
            removed.append(path)
        else:
            copied = deepcopy(row)
            result.append(copied)
            by_path[path] = copied
    return result, removed
