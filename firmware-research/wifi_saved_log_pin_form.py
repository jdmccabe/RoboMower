"""Open a one-use masked local PIN form for the saved log Wi-Fi test."""
import argparse
import subprocess
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path

import local_pin_form as form
import wifi_saved_collector_log as transfer


class Handler(form.Handler):
    def do_GET(self):
        if not self.valid_host() or self.path != '/' + form.TOKEN:
            self.reply(404, 'Not found')
            return
        self.reply(200, f'''<!doctype html><html><head><title>Saved mower log Wi-Fi test</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>body{{font:18px system-ui;max-width:560px;margin:48px auto;padding:24px}}input,button{{font:inherit;padding:12px;margin:12px 0}}</style>
</head><body><h1>Saved mower log Wi-Fi test</h1>
<p>Use the mower PIN once over Bluetooth to open a local connection. The PC reads one saved log over Wi-Fi and restores the Husqvarna server afterward.</p>
<form method="post" action="/{form.TOKEN}" autocomplete="off">
<input type="hidden" name="csrf" value="{form.FORM_TOKEN}">
<label for="pin">Mower PIN</label><br><input id="pin" name="pin" type="password" inputmode="numeric"
pattern="[0-9]{{4}}" maxlength="4" minlength="4" required autocomplete="off" autofocus><br>
<button type="submit">Test Wi-Fi saved log</button></form></body></html>''')


def main(run):
    run, *_ = transfer.validate(run)
    transfer.witness()
    form.STATE_FILE = run / 'pin-form-state.json'
    transfer.require(not form.STATE_FILE.exists(), 'New one-use form required')

    def execute(pin):
        try:
            command = [str(transfer.ROOT / 'tools/ble-venv/Scripts/python.exe'),
                       str(transfer.ROOT / 'wifi_saved_collector_log.py'), '--run', str(run), '--execute']
            process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                       text=True, cwd=transfer.ROOT, creationflags=subprocess.CREATE_NO_WINDOW)
            process.stdin.write(pin + '\n')
            process.stdin.close()
            pin = None
            form.STATE.update(helperPid=process.pid)
            form.save_state()
            form.STATE.update(helperExitCode=process.wait(), phase='helper_exited')
        except Exception as error:
            form.STATE.update(phase='launcher_error', errorType=type(error).__name__)
        finally:
            (run / 'stop-firewall').touch()
            form.save_state()

    form.execute = execute
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    form.STATE.update(phase='awaiting_local_input', report=str(run / 'wifi-log-result.json'),
                      url=f'http://127.0.0.1:{server.server_port}/{form.TOKEN}')
    form.save_state()

    def expiry():
        deadline = time.monotonic() + 16 * 60
        while time.monotonic() < deadline:
            if form.STATE['phase'] in ('helper_exited', 'launcher_error'):
                break
            time.sleep(1)
        with form.LOCK:
            if form.STATE['phase'] == 'awaiting_local_input':
                form.STATE['phase'] = 'expired_without_submission'
                (run / 'stop-firewall').touch()
                form.save_state()
        server.shutdown()

    threading.Thread(target=expiry, daemon=True).start()
    try:
        server.serve_forever()
    finally:
        server.server_close()


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--run', type=Path, required=True)
    main(cli.parse_args().run)
