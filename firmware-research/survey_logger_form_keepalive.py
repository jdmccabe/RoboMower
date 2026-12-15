"""Reuse the public keeper and one-use form for this sealed survey update."""
from pathlib import Path
import survey_logger_host

source=(survey_logger_host.package.ROOT/'native_log_reconnect_form_keepalive.py').read_text()
for old,new in [('import native_log_reconnect_host as h','import survey_logger_host as h'),
                ('h.release.digest(h.release.release.RELEASE)','h.package.digest(h.release.RELEASE)')]:
    if source.count(old)!=1:raise ValueError('Existing keeper binding differs')
    source=source.replace(old,new)
exec(compile(source,str(Path(__file__).resolve())+':existing-public-keeper','exec'),globals())
