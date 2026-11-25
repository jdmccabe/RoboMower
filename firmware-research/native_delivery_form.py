"""One-use local owner PIN form for the sealed logging update or exact restore."""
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
import native_delivery_install as install

ROOT, PRIVATE = install.ROOT, install.PRIVATE
RUN = None
LIFETIME = 12 * 60 * 60


def target(run):
    run = run.resolve(strict=True)
    install.owner.require(run.is_relative_to((PRIVATE / 'forms').resolve()) and run.is_dir(), 'Private prepared form required.')
    path = run / 'target.json'
    install.owner.require(path.stat().st_size < 4096, 'Bounded form target required.')
    document = json.loads(path.read_bytes())
    mode = document['mode']
    item = install.package.bundle(mode)
    execution = PRIVATE / 'execution' / run.name
    expected = dict(mode=mode, release_sha256=item['release_sha256'],
                    helper_sha256=sha256(Path(install.__file__).read_bytes()).hexdigest(),
                    form_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                    before_sha256=item['before_sha256'], after_sha256=item['after_sha256'])
    install.owner.require(document == expected and not execution.exists(), 'Exact unused signed-update form required.')
    return document, execution


def prepare(run, mode):
    run = run.resolve()
    install.owner.require(run.is_relative_to((PRIVATE / 'forms').resolve()) and not run.exists(), 'New private form directory required.')
    item = install.package.bundle(mode)
    run.mkdir(parents=True)
    document = dict(mode=mode, release_sha256=item['release_sha256'],
                    helper_sha256=sha256(Path(install.__file__).read_bytes()).hexdigest(),
                    form_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                    before_sha256=item['before_sha256'], after_sha256=item['after_sha256'])
    install.claim(run, 'target.json', document)
    return target(run)[0]


def execute(pin):
    try:
        document, execution = target(RUN)
        # Only stdin holds the PIN. No command line argument, saved payload,
        # captured process output or browser state contains it.
        command = [str(ROOT / 'tools/ble-venv/Scripts/python.exe'), '-B',
                   str(ROOT / 'native_delivery_install.py'), '--execute', '--mode', document['mode'], '--run', str(execution)]
        process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL, text=True, cwd=ROOT.parent,
                                   creationflags=subprocess.CREATE_NO_WINDOW)
        process.stdin.write(pin + '\n')
        process.stdin.close()
        pin = None
        exit_code = process.wait(timeout=1800)
        report = execution / 'result.json'
        record = json.loads(report.read_bytes())
        form.STATE.update(phase='helper_exited', helperExitCode=exit_code, status=record['status'], report=str(report))
    except Exception as error:
        # An uncertain helper may still be running: never relaunch or kill it.
        form.STATE.update(phase='launcher_review_required', errorType=type(error).__name__)
    finally:
        pin = None
        form.save_state()


class Handler(form.Handler):
    def do_GET(self):
        if not self.valid_host() or self.path != '/' + form.TOKEN:
            self.reply(404, 'Not found')
            return
        if form.STATE['phase'] != 'awaiting_local_input':
            self.reply(200, '<!doctype html><title>Mower update</title><h1>Update submitted</h1><p>This form cannot submit another PIN. Codex will report the result.</p>')
            return
        document, _ = target(RUN)
        restoring = document['mode'] == 'restore'
        heading = 'Restore exact logging baseline' if restoring else 'Install onboard log delivery'
        action = ('Read back the retained signed pair, stage the exact baseline restore, and restart once.' if restoring else
                  'Upload and read back the signed logging update and its restore pair, stage the logging update, and restart once.')
        token, csrf = html.escape(form.TOKEN), html.escape(form.FORM_TOKEN)
        self.reply(200, f'''<!doctype html><html><head><title>{heading}</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>body{{font:18px system-ui;max-width:600px;margin:36px auto;padding:24px}}input,button{{font:inherit;padding:12px;margin:12px 0}}small{{display:block;line-height:1.5}}</style></head>
<body><h1>{heading}</h1><p>{action}</p><p>The helper first checks the mower's identity, complete firmware image, battery (at least 25%) and stationary state. It then checks the running firmware after the restart. No encryption, motion command or security-setting change is added.</p>
<form method="post" action="/{token}" autocomplete="off"><input type="hidden" name="csrf" value="{csrf}">
<label for="pin">Mower PIN</label><br><input id="pin" name="pin" type="password" inputmode="numeric" pattern="[0-9]{{4}}" maxlength="4" minlength="4" required autocomplete="off" autofocus><br>
<button type="submit">{heading}</button></form><small>The PIN is used once for normal owner access and is never saved or logged. Leave the mower stopped nearby, phone Bluetooth off and Pico disconnected. Leave the mower's PIN screen untouched. The complete operation can take up to 30 minutes. This form remains available for twelve hours.</small></body></html>''')


def serve(run):
    global RUN
    target(run)
    RUN = run.resolve(strict=True)
    install.owner.require(not (RUN / 'form-state.json').exists(), 'Preserve the previous form submission.')
    form.STATE_FILE, form.execute = RUN / 'form-state.json', execute
    form.STATE.clear()
    form.STATE.update(phase='awaiting_local_input')
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    form.STATE['url'] = f'http://127.0.0.1:{server.server_port}/{form.TOKEN}'
    form.save_state()

    def expire():
        deadline = time.monotonic() + LIFETIME
        while time.monotonic() < deadline:
            if form.STATE['phase'] in ('helper_exited', 'launcher_review_required'):
                break
            time.sleep(1)
        with form.LOCK:
            if form.STATE['phase'] == 'awaiting_local_input':
                form.STATE['phase'] = 'expired_without_submission'
                form.save_state()
        server.shutdown()

    threading.Thread(target=expire, daemon=True).start()
    try:
        server.serve_forever()
    finally:
        server.server_close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', type=Path, required=True)
    parser.add_argument('--mode', choices=('diagnostic', 'restore'), default='diagnostic')
    parser.add_argument('--prepare', action='store_true')
    args = parser.parse_args()
    if args.prepare:
        prepare(args.run, args.mode)
        print('ONE_USE_OWNER_UPDATE_FORM_PREPARED_NOT_OPENED')
    else:
        serve(args.run)
