"""One-use loopback form for a fixed owner login, level check and logout."""
import argparse
from hashlib import sha256
import html
import json
from http.server import ThreadingHTTPServer
import re
import subprocess
import threading
import time
from pathlib import Path

import local_pin_form as form
from owner_operator_session import ROOT,VERSION,SCHEMA_SHA256,require

PRIVATE=ROOT.parent/'app/private/owner-operator'
FORM_LIFETIME_SECONDS=12*60*60
RUN=None


def target(run):
    run=run.resolve(strict=True)
    require(run.is_dir() and run.is_relative_to(PRIVATE.resolve()),'Use a prepared private owner-check directory.')
    path=run/'target.json';require(path.stat().st_size<=4096,'The prepared owner target is invalid.')
    config=json.loads(path.read_text(encoding='utf-8'))
    require(set(config)=={'address','serial','version','reader_sha256','session_sha256','schema_sha256'}
        and config['version']==VERSION and config['schema_sha256']==SCHEMA_SHA256
        and re.fullmatch(r'(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}',config['address'])
        and type(config['serial']) is int and 0<config['serial']<=0xffffffff,'The prepared owner target differs.')
    require(config['reader_sha256']==sha256((ROOT/'check_owner_operator.py').read_bytes()).hexdigest()
        and config['session_sha256']==sha256((ROOT/'owner_operator_session.py').read_bytes()).hexdigest(),
        'The reviewed owner login helper changed; prepare a new form.')
    return config


def execute(pin):
    try:
        config=target(RUN)
        process=subprocess.run([str(ROOT/'tools/ble-venv/Scripts/python.exe'),str(ROOT/'check_owner_operator.py'),'--execute',
            '--address',config['address'],'--serial',str(config['serial'])],input=pin+'\n',capture_output=True,
            text=True,encoding='utf-8',cwd=ROOT,timeout=75,creationflags=subprocess.CREATE_NO_WINDOW)
        pin=None
        summary=json.loads(process.stdout.strip().splitlines()[-1]);path=Path(summary['output']).resolve()
        require(path.is_relative_to((PRIVATE/'captures').resolve()) and path.suffix=='.json' and path.stat().st_size<=65536,
            'The owner-check result path is invalid.')
        form.STATE.update(phase='helper_exited',helperExitCode=process.returncode,status=summary['status'],report=str(path))
    except Exception as error:form.STATE.update(phase='launcher_error',errorType=type(error).__name__)
    finally:pin=None;form.save_state()


class Handler(form.Handler):
    def do_GET(self):
        if not self.valid_host() or self.path!='/'+form.TOKEN:self.reply(404,'Not found');return
        if form.STATE['phase']!='awaiting_local_input':
            self.reply(200,'<!doctype html><title>Owner check</title><h1>Check submitted</h1><p>This form cannot submit another PIN. Codex will report the result.</p>');return
        self.reply(200,f'''<!doctype html><html><head><title>Mower owner login</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>body{{font:18px system-ui;max-width:560px;margin:40px auto;padding:24px}}input,button{{font:inherit;padding:12px;margin:12px 0}}small{{display:block;line-height:1.5}}</style></head>
<body><h1>Test mower owner login</h1><p>Enter the mower PIN for one normal Bluetooth owner login. The check reads its access level, then logs out.</p>
<form method="post" action="/{html.escape(form.TOKEN)}" autocomplete="off">
<input type="hidden" name="csrf" value="{html.escape(form.FORM_TOKEN)}">
<label for="pin">Mower PIN</label><br><input id="pin" name="pin" type="password" inputmode="numeric" pattern="[0-9]{{4}}" maxlength="4" minlength="4" required autocomplete="off" autofocus><br>
<button type="submit">Test owner login and logout</button></form>
<small>This one-use form stays available for 12 hours. The PIN stays on this PC until one Bluetooth login. It is not logged or saved. No setting, firmware or motion command is sent. Keep the mower within Bluetooth range.</small></body></html>''')


def main(run):
    global RUN
    target(run);RUN=run.resolve(strict=True)
    require(not(RUN/'form-state.json').exists(),'Prepare a new one-use form.')
    form.STATE_FILE=RUN/'form-state.json';form.execute=execute
    form.STATE.clear();form.STATE.update(phase='awaiting_local_input')
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    form.STATE['url']=f'http://127.0.0.1:{server.server_port}/{form.TOKEN}';form.save_state()
    def expire():
        deadline=time.monotonic()+FORM_LIFETIME_SECONDS
        while time.monotonic()<deadline:
            if form.STATE['phase'] in ('helper_exited','launcher_error'):break
            time.sleep(1)
        with form.LOCK:
            if form.STATE['phase']=='awaiting_local_input':form.STATE['phase']='expired_without_submission';form.save_state()
        server.shutdown()
    threading.Thread(target=expire,daemon=True).start()
    try:server.serve_forever()
    finally:server.server_close()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--run',type=Path,required=True)
    main(parser.parse_args().run)
