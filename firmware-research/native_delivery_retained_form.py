"""One-use loopback PIN form for the verified, already-uploaded owner update."""
import argparse
from hashlib import sha256
import html
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import subprocess
import threading
import time

import local_pin_form as form
import native_delivery_retained_install as retained

install = retained.install
ROOT, PRIVATE = install.ROOT, install.PRIVATE
RUN = None
LIFETIME = 12*60*60


def document(mode):
    item = install.package.bundle(mode)
    qualification = PRIVATE/'pc-flow-qualification-01/result.json'
    proof = json.loads(qualification.read_bytes())
    install.owner.require(proof['status'] == 'CURRENT_PC_LINK_FLOW_AND_RETAINED_CHECKS_PASSED'
                          and proof['tests'] == 30 and proof['failures'] == proof['errors'] == proof['skipped'] == 0,
                          'The exact retained-installer qualification is required.')
    sources = {name.replace('\\','/'):digest for name,digest in proof['source_sha256'].items()}
    for name in ('native_delivery_ble_complete.py','native_delivery_retained_install.py','native_delivery_wifi_upload.py'):
        install.owner.require(sources['firmware-research/'+name] == sha256((ROOT/name).read_bytes()).hexdigest(),
                              'Retained installer source changed after its qualification.')
    return dict(mode=mode,release_sha256=item['release_sha256'],
                helper_sha256=sha256(Path(retained.__file__).read_bytes()).hexdigest(),
                form_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                qualification_sha256=sha256(qualification.read_bytes()).hexdigest(),
                transfer_receipt_sha256=retained.receipt(item),
                before_sha256=item['before_sha256'],after_sha256=item['after_sha256'])


def target(run):
    run = run.resolve(strict=True)
    install.owner.require(run.is_relative_to((PRIVATE/'retained-forms').resolve()) and run.is_dir(),
                          'Prepared private retained-installation form required.')
    path = run/'target.json'
    install.owner.require(path.stat().st_size < 4096,'Bounded form target required.')
    selected = json.loads(path.read_bytes())
    execution = PRIVATE/'retained-execution'/run.name
    install.owner.require(selected == document(selected['mode']) and not execution.exists(),
                          'Exact unused retained-installation form required.')
    return selected,execution


def prepare(run,mode):
    run = run.resolve()
    install.owner.require(run.is_relative_to((PRIVATE/'retained-forms').resolve()) and not run.exists(),
                          'New private retained-installation form required.')
    selected = document(mode)
    run.mkdir(parents=True)
    install.claim(run,'target.json',selected)
    return target(run)[0]


def execute(pin):
    try:
        selected,execution = target(RUN)
        command = [str(ROOT/'tools/ble-venv/Scripts/python.exe'),'-B',str(ROOT/'native_delivery_retained_install.py'),
                   '--execute','--mode',selected['mode'],'--run',str(execution)]
        process = subprocess.Popen(command,stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                                   text=True,cwd=ROOT.parent,creationflags=subprocess.CREATE_NO_WINDOW)
        process.stdin.write(pin+'\n'); process.stdin.close(); pin = None
        exit_code = process.wait(timeout=1800)
        result = json.loads((execution/'result.json').read_bytes())
        form.STATE.update(phase='helper_exited',helperExitCode=exit_code,status=result['status'],report=str(execution/'result.json'))
    except Exception as error:
        form.STATE.update(phase='launcher_review_required',errorType=type(error).__name__)
    finally:
        pin = None; form.save_state()


class Handler(form.Handler):
    def do_GET(self):
        if not self.valid_host() or self.path != '/'+form.TOKEN:
            self.reply(404,'Not found'); return
        if form.STATE['phase'] != 'awaiting_local_input':
            self.reply(200,'<!doctype html><title>Mower update</title><h1>Update submitted</h1><p>This form cannot submit another PIN. Codex will report the result.</p>'); return
        selected,_ = target(RUN)
        heading = 'Install verified onboard log delivery' if selected['mode'] == 'diagnostic' else 'Restore exact logging baseline'
        token,csrf = html.escape(form.TOKEN),html.escape(form.FORM_TOKEN)
        self.reply(200,f'''<!doctype html><html><head><title>{heading}</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>body{{font:18px system-ui;max-width:620px;margin:36px auto;padding:24px}}input,button{{font:inherit;padding:12px;margin:12px 0}}small{{display:block;line-height:1.5}}</style></head>
<body><h1>{heading}</h1><p>The update and exact restore are already uploaded and byte-verified. This helper reads them back again, stages the selected signed package and sends one normal owner restart.</p>
<p>It first verifies identity, the complete current firmware, at least25% battery, stopped state and idle/disconnected FOTA. After restarting it checks every firmware block and observes a stable minute. No encryption, motion command or security-setting change is added.</p>
<form method="post" action="/{token}" autocomplete="off"><input type="hidden" name="csrf" value="{csrf}">
<label for="pin">Mower PIN</label><br><input id="pin" name="pin" type="password" inputmode="numeric" pattern="[0-9]{{4}}" maxlength="4" minlength="4" required autocomplete="off" autofocus><br>
<button type="submit">{heading}</button></form><small>The PIN authorizes one ordinary owner login and is never saved or logged. Keep the mower stopped nearby, phone Bluetooth off and Pico disconnected. Leave the mower's PIN screen untouched. This form remains available for twelve hours.</small></body></html>''')


def serve(run):
    global RUN
    target(run); RUN = run.resolve(strict=True)
    install.owner.require(not (RUN/'form-state.json').exists(),'Preserve prior form state.')
    form.STATE_FILE,form.execute = RUN/'form-state.json',execute
    form.STATE.clear(); form.STATE.update(phase='awaiting_local_input')
    server = ThreadingHTTPServer(('127.0.0.1',0),Handler)
    form.STATE['url'] = f'http://127.0.0.1:{server.server_port}/{form.TOKEN}'; form.save_state()
    def expire():
        deadline = time.monotonic()+LIFETIME
        while time.monotonic() < deadline:
            if form.STATE['phase'] in ('helper_exited','launcher_review_required'): break
            time.sleep(1)
        with form.LOCK:
            if form.STATE['phase'] == 'awaiting_local_input':
                form.STATE['phase'] = 'expired_without_submission'; form.save_state()
        server.shutdown()
    threading.Thread(target=expire,daemon=True).start()
    try: server.serve_forever()
    finally: server.server_close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run',type=Path,required=True)
    parser.add_argument('--mode',choices=('diagnostic','restore'),default='diagnostic')
    parser.add_argument('--prepare',action='store_true')
    args = parser.parse_args()
    if args.prepare:
        prepare(args.run,args.mode); print('ONE_USE_RETAINED_INSTALLATION_FORM_PREPARED_NOT_OPENED')
    else: serve(args.run)
