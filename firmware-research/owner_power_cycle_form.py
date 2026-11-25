"""One-use loopback owner PIN form for the fixed ordinary PowerCycle test."""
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
import owner_power_cycle as cycle

RUN = None
LIFETIME = 12 * 60 * 60


def target(run):
    run = run.resolve(strict=True)
    cycle.require(run.is_dir() and run.is_relative_to(cycle.PRIVATE.resolve()), 'Prepared private form required')
    path = run / 'target.json'
    cycle.require(path.stat().st_size < 4096, 'Bounded prepared target required')
    prepared = json.loads(path.read_bytes())
    expected = {'helper_sha256': sha256(Path(cycle.__file__).read_bytes()).hexdigest(),
                'form_sha256': sha256(Path(__file__).read_bytes()).hexdigest(),
                'qualification_sha256': sha256((cycle.PRIVATE / 'qualification.json').read_bytes()).hexdigest(),
                'preflight_sha256': sha256((cycle.PRIVATE / 'public-preflight/result.json').read_bytes()).hexdigest()}
    cycle.require(prepared == expected and not (run / 'cycle').exists(), 'Exact unused ordinary-cycle target required')
    qualified = json.loads((cycle.PRIVATE / 'qualification.json').read_bytes())
    preflight = json.loads((cycle.PRIVATE / 'public-preflight/result.json').read_bytes())
    cycle.require(qualified['status'] == 'OWNER_OPERATOR_POWER_CYCLE_OFFLINE_QUALIFIED_NOT_LIVE'
                  and qualified['tests'] == 10 and qualified['source_sha256']['owner_power_cycle.py'] == prepared['helper_sha256']
                  and preflight['status'] == 'PUBLIC_OWNER_CYCLE_PREFLIGHT_VERIFIED_NOT_SENT'
                  and preflight['image_sha256'] == cycle.IMAGE_SHA and len(preflight['blocks']) == 128
                  and not preflight['pin_submitted_once'] and not preflight['cycle_may_have_been_sent'],
                  'Passed offline/public preflight required')
    return prepared


def execute(pin):
    try:
        target(RUN)
        result = subprocess.run([str(cycle.ROOT / 'tools/ble-venv/Scripts/python.exe'), '-B',
                                 str(cycle.ROOT / 'owner_power_cycle.py'), '--execute', '--run', str(RUN / 'cycle')],
                                input=pin + '\n', capture_output=True, text=True, encoding='utf-8',
                                cwd=cycle.ROOT.parent, timeout=220, creationflags=subprocess.CREATE_NO_WINDOW)
        pin = None
        report = RUN / 'cycle/result.json'
        record = json.loads(report.read_bytes())
        form.STATE.update(phase='helper_exited', helperExitCode=result.returncode,
                          status=record['status'], report=str(report))
    except Exception as error:
        form.STATE.update(phase='launcher_error', errorType=type(error).__name__)
    finally:
        pin = None
        form.save_state()


class Handler(form.Handler):
    def do_GET(self):
        if not self.valid_host() or self.path != '/' + form.TOKEN:
            self.reply(404, 'Not found')
            return
        if form.STATE['phase'] != 'awaiting_local_input':
            self.reply(200, '<!doctype html><title>Restart test</title><h1>Test submitted</h1><p>This form cannot submit another PIN. Codex will check the result.</p>')
            return
        token, csrf = html.escape(form.TOKEN), html.escape(form.FORM_TOKEN)
        self.reply(200, f'''<!doctype html><html><head><title>Owner-authorized restart</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>body{{font:18px system-ui;max-width:560px;margin:36px auto;padding:24px}}input,button{{font:inherit;padding:12px;margin:12px 0}}small{{display:block;line-height:1.5}}</style></head>
<body><h1>Restart mower once</h1><p>Enter your mower PIN for one normal Bluetooth owner login and one native PowerCycle test.</p>
<p>The helper rechecks the current firmware, battery and stopped state first. It supplies no firmware and sends no installer, settings or motion command.</p>
<form method="post" action="/{token}" autocomplete="off"><input type="hidden" name="csrf" value="{csrf}">
<label for="pin">Mower PIN</label><br><input id="pin" name="pin" type="password" inputmode="numeric" pattern="[0-9]{{4}}" maxlength="4" minlength="4" required autocomplete="off" autofocus><br>
<button type="submit">Restart mower once</button></form><small>The PIN stays on this PC until one ordinary Bluetooth login. It is never saved or logged. Keep the mower nearby and stopped, with phone Bluetooth off. Leave the mower's PIN screen untouched. This form remains available for twelve hours.</small></body></html>''')


def main(run):
    global RUN
    target(run)
    RUN = run.resolve(strict=True)
    cycle.require(not (RUN / 'form-state.json').exists(), 'New one-use form required')
    form.STATE_FILE, form.execute = RUN / 'form-state.json', execute
    form.STATE.clear()
    form.STATE.update(phase='awaiting_local_input')
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    form.STATE['url'] = f'http://127.0.0.1:{server.server_port}/{form.TOKEN}'
    form.save_state()
    def expire():
        deadline = time.monotonic() + LIFETIME
        while time.monotonic() < deadline:
            if form.STATE['phase'] in ('helper_exited', 'launcher_error'):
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
    main(parser.parse_args().run)
