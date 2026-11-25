"""Run all15 qualified lifecycle/readiness cases against the new exact pair."""
from pathlib import Path

source = Path(__file__).with_name('test_logging_owner_execute.py').read_text()
assert source.count('import logging_owner_execute as h') == 1
assert source.count('h.install.bound.save, kernel.save') == 1
source = source.replace('h.install.bound.save, kernel.save',
    'h.install.bound.save, h.install.bound.bound.save, kernel.save')
exec(compile(source.replace('import logging_owner_execute as h',
    'import logging_tls_execute as h'), __file__ + ':qualified_cases', 'exec'))
