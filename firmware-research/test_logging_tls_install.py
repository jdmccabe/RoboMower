"""Run all21 fixed installer cases with the new current/target/rollback bindings."""
from pathlib import Path

source = Path(__file__).with_name('test_logging_owner_install.py').read_text()
assert source.count('import logging_owner_install as exported') == 1
exec(compile(source.replace('import logging_owner_install as exported',
    'import logging_tls_install as exported'), __file__ + ':qualified_cases', 'exec'))
