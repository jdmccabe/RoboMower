"""Run the existing ordinary owner installer with the exact survey pair."""
from pathlib import Path
import survey_logger_package as package

source=(package.ROOT/'native_log_reconnect_host.py').read_text()
for old,new in [('import native_log_reconnect_package as package','import survey_logger_package as package'),
                ('import native_log_reconnect_release as release','import survey_logger_release as release')]:
    if source.count(old)!=1:raise ValueError('Existing installer binding differs')
    source=source.replace(old,new)
exec(compile(source,str(Path(__file__).resolve())+':existing-owner-installer','exec'),globals())
