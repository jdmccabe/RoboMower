"""One-use loopback PIN form for the fixed three-session transfer only."""
import argparse
import html
import subprocess
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path
import local_pin_form as form
import verified_worker_upload as upload

RUN=None

def execute(pin):
    try:
        process=subprocess.Popen([str(upload.ROOT/'tools/ble-venv/Scripts/python.exe'),
            str(upload.ROOT/'verified_worker_upload.py'),'--run',str(RUN),'--execute'],
            stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
            text=True,cwd=upload.ROOT,creationflags=subprocess.CREATE_NO_WINDOW)
        process.stdin.write(pin+'\n');process.stdin.close();pin=None
        form.STATE.update(helperPid=process.pid);form.save_state()
        form.STATE.update(helperExitCode=process.wait(),phase='helper_exited')
    except Exception as error:
        form.STATE.update(phase='launcher_error',errorType=type(error).__name__)
    finally:
        pin=None;form.save_state()

class Handler(form.Handler):
    def do_GET(self):
        if not self.valid_host() or self.path!='/'+form.TOKEN:
            self.reply(404,'Not found');return
        self.reply(200,f'''<!doctype html><html><head><title>Mower PIN - local entry</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>body{{font:18px system-ui;max-width:560px;margin:48px auto;padding:24px}}input,button{{font:inherit;padding:12px;margin:12px 0}}small{{display:block;line-height:1.5}}</style></head>
<body><h1>Mower PIN</h1><p>Check the installed firmware over Wi-Fi, then upload the signed diagnostic and restore packages. Every uploaded byte is checked over Bluetooth afterward.</p>
<form method="post" action="/{html.escape(form.TOKEN)}" autocomplete="off">
<input type="hidden" name="csrf" value="{html.escape(form.FORM_TOKEN)}">
<label for="pin">PIN</label><br><input id="pin" name="pin" type="password" inputmode="numeric" pattern="[0-9]{{4}}" maxlength="4" minlength="4" required autocomplete="off" autofocus><br>
<button type="submit">Verify Wi-Fi and upload packages</button></form>
<small>No installer runs in this step. Husqvarna's server is restored afterward. Keep the Pico connected and the motor outputs unplugged.</small>
<p><small>The PIN stays on this PC until one Bluetooth login. It is not logged or saved.</small></p></body></html>''')

def main(run):
    global RUN
    upload.validate_run(run);RUN=run.resolve(strict=True)
    upload.package.require(not(RUN/'pin-form-state.json').exists(),'New one-use form required')
    form.STATE_FILE=RUN/'pin-form-state.json';form.REPORT=RUN/'mower-report.json';form.execute=execute
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    form.STATE.update(phase='awaiting_local_input',report=str(form.REPORT),url=f'http://127.0.0.1:{server.server_port}/{form.TOKEN}')
    form.save_state()
    def expiry():
        end=time.monotonic()+20*60
        while time.monotonic()<end:
            if form.STATE['phase'] in ('helper_exited','launcher_error'):break
            time.sleep(1)
        if form.STATE['phase']=='awaiting_local_input':
            form.STATE['phase']='expired_without_submission';form.save_state();(RUN/'stop-firewall').touch()
        server.shutdown()
    threading.Thread(target=expiry,daemon=True).start()
    try:server.serve_forever()
    finally:server.server_close()

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--run',type=Path,required=True)
    main(parser.parse_args().run)
