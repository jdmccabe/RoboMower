"""Bind the unchanged owner workflow to the fixed pull logger and exact restore."""
from pathlib import Path
import pull_logger_package as package

source = (package.ROOT / 'native_log_reconnect_host.py').read_text()
for module in ('package', 'release'):
    old = 'import native_log_reconnect_' + module + ' as ' + module
    if source.count(old) != 1:
        raise ValueError('Installer binding changed')
    source = source.replace(old, 'import pull_logger_' + module + ' as ' + module)
exec(compile(source, str(Path(__file__).resolve()) + ':owner-workflow', 'exec'), globals())
