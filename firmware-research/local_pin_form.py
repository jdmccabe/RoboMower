"""Loopback-only, one-use PIN form. Never logs or stores the PIN."""
import json
import argparse
import ipaddress
import re
import secrets
import subprocess
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

ROOT = Path(__file__).resolve().parent
STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
REPORT = ROOT / "private" / f"operator-check-{STAMP}.json"
STATE_FILE = ROOT / "private" / f"operator-browser-{STAMP}.json"
TOKEN = secrets.token_urlsafe(32)
FORM_TOKEN = secrets.token_urlsafe(32)
STATE = {"phase": "starting", "report": str(REPORT)}
LOCK = threading.Lock()
CAPTURE_STATE = None
DEFER_CAPTURE = False
TLS_RUN = None


def start_prepared_capture():
    run = CAPTURE_STATE.parent
    job = json.loads((run / 'prepared-arm.json').read_text(encoding='utf-8-sig'))
    address = ipaddress.ip_address(job.get('ip', ''))
    subnet = ipaddress.ip_network('192.168.51.0/24')
    if (address not in subnet or address in (subnet.network_address, subnet.broadcast_address, ipaddress.ip_address('192.168.51.1'))
            or job.get('mac', '').lower() != '02:00:00:00:00:02'):
        raise ValueError('Unexpected prepared mower target')
    state = json.loads(CAPTURE_STATE.read_text(encoding='utf-8-sig'))
    if state.get('phase') != 'awaiting_verified_target':
        raise RuntimeError('Recorder is not ready')
    with (run / 'arm.json').open('x', encoding='utf-8') as target:
        json.dump(job, target)
    deadline = time.monotonic() + 75
    ping_sent = False
    while time.monotonic() < deadline:
        state = json.loads(CAPTURE_STATE.read_text(encoding='utf-8-sig'))
        if state.get('phase') == 'error':
            raise RuntimeError('Capture setup failed; PIN not submitted')
        if state.get('phase') == 'recording':
            if not ping_sent:
                subprocess.run(['ping.exe', '-n', '1', '-w', '1000', job['ip']],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               creationflags=subprocess.CREATE_NO_WINDOW, timeout=5)
                ping_sent = True
            samples = state.get('counterSamples', [])
            if samples:
                for group in json.loads(samples[-1]['counters']):
                    for component in group['Components']:
                        if component['Id'] != state['hotspotComponent']['Id']:
                            continue
                        for counter in component['Counters']:
                            if (counter['Type'] == 'Flows' and counter['Inbound']['Packets'] > 0
                                    and counter['Outbound']['Packets'] > 0):
                                (run / 'traffic-verified').touch(exist_ok=True)
            started = datetime.fromisoformat(state['startedUtc'].replace('Z', '+00:00'))
            age = (datetime.now(timezone.utc) - started).total_seconds()
            if state.get('trafficVerified') and 30 <= age <= 120:
                return
        time.sleep(1)
    raise RuntimeError('Capture preparation timed out; PIN not submitted')


def save_state():
    STATE_FILE.write_text(json.dumps(STATE, indent=2), encoding="utf-8")


def execute(pin):
    try:
        if DEFER_CAPTURE:
            start_prepared_capture()
        inventory = json.loads((ROOT / "private/ble-nearby-20260912.json").read_text())
        address = inventory["devices"][0]["address"]
        if not re.fullmatch(r"(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}", address):
            raise ValueError("Invalid target address")
        command = [str(ROOT / "tools/ble-venv/Scripts/python.exe"),
             str(ROOT / "ble_operator_check.py"), "--address", address,
             "--output", str(REPORT), "--pin-stdin"]
        if TLS_RUN is not None:
            local_mode = json.loads((TLS_RUN / 'test-config.json').read_text(encoding='utf-8-sig')).get('mode')
            helper = 'wifi_transport_capture.py' if local_mode == 'private-lan' else 'ble_tls_trust_test.py'
            if local_mode == 'private-lan' and json.loads((TLS_RUN / 'test-config.json').read_text(encoding='utf-8-sig')).get('probe') == 'version-only':
                helper = 'wifi_link_probe.py'
            if local_mode == 'private-lan' and json.loads((TLS_RUN / 'test-config.json').read_text(encoding='utf-8-sig')).get('probe') == 'file-roundtrip':
                helper = 'wifi_file_probe.py'
            if local_mode == 'private-lan' and json.loads((TLS_RUN / 'test-config.json').read_text(encoding='utf-8-sig')).get('probe') == 'signed-inert-upload':
                helper = 'owner_inert_upload.py'
            if local_mode == 'private-lan' and json.loads((TLS_RUN / 'test-config.json').read_text(encoding='utf-8-sig')).get('probe') == 'signed-flash-workers':
                helper = 'ram_worker_upload.py'
            command = [str(ROOT / 'tools/ble-venv/Scripts/python.exe'),
                       str(ROOT / helper), '--run', str(TLS_RUN)]
        elif CAPTURE_STATE is not None:
            command.extend(['--capture-state', str(CAPTURE_STATE)])
        process = subprocess.Popen(
            command,
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, text=True, cwd=ROOT,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        process.stdin.write(pin + "\n")
        process.stdin.close()
        pin = None
        STATE["helperExitCode"] = process.wait()
        STATE["phase"] = "helper_exited"
    except Exception as error:
        STATE["phase"] = "launcher_error"
        STATE["errorType"] = type(error).__name__
    finally:
        pin = None
        save_state()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def reply(self, code, content):
        encoded = content.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(encoded)

    def valid_host(self):
        return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

    def do_GET(self):
        if not self.valid_host() or self.path != "/" + TOKEN:
            self.reply(404, "Not found")
            return
        button = 'Test local TLS connection' if TLS_RUN is not None else 'Check for update'
        purpose = ('Temporarily direct one update check to this PC, test its certificate, and restore the original server. '
                   'The test server supplies no firmware.' if TLS_RUN is not None else
                   'One login attempt and one firmware download check. No firmware installation.')
        if TLS_RUN is not None and json.loads((TLS_RUN / 'test-config.json').read_text(encoding='utf-8-sig')).get('mode') == 'quick-tunnel':
            button = 'Test approved HTTPS tunnel'
            purpose = ('One update check through the Cloudflare tunnel you approved. Cloudflare handles the update request; '
                       'your PIN stays local. The original Husqvarna server is restored afterward. No firmware installation.')
        if TLS_RUN is not None and json.loads((TLS_RUN / 'test-config.json').read_text(encoding='utf-8-sig')).get('mode') == 'private-lan':
            button = 'Test local Wi-Fi connection'
            purpose = ('Temporarily direct one update check to this PC and record its first connection. '
                       'The recorder sends no firmware or commands. The original Husqvarna server is restored afterward.')
            if json.loads((TLS_RUN / 'test-config.json').read_text(encoding='utf-8-sig')).get('probe') == 'version-only':
                button = 'Read version over Wi-Fi'
                purpose = ('Temporarily direct one update check to this PC, establish a TIF link and read the firmware version. '
                           'No firmware is supplied or installed. The original Husqvarna server is restored afterward.')
            if json.loads((TLS_RUN / 'test-config.json').read_text(encoding='utf-8-sig')).get('probe') == 'file-roundtrip':
                button = 'Test Wi-Fi file transfer'
                purpose = ('Upload one new 192 KiB temporary test file, read it back byte for byte, then remove it. '
                           'Existing files are preserved. No installer runs and no firmware is changed. '
                           'The original Husqvarna server is restored afterward.')
            if json.loads((TLS_RUN / 'test-config.json').read_text(encoding='utf-8-sig')).get('probe') == 'signed-inert-upload':
                button = 'Upload signed RAM test'
                purpose = ('Upload the prepared signed 132 KiB inert RAM-test package and its signature, then read both back. '
                           'The two verified files remain for a separate test. No installer is staged or run, and no reset is sent. '
                           'The original Husqvarna server is restored afterward.')
            if json.loads((TLS_RUN / 'test-config.json').read_text(encoding='utf-8-sig')).get('probe') == 'signed-flash-workers':
                button = 'Upload signed write-and-restore test'
                purpose = ('Upload the diagnostic and restore packages in two short Wi-Fi connections, '
                           'using one PIN login, then verify every byte over Bluetooth. '
                           'This step does not stage or run either package. Husqvarna’s server is restored afterward. '
                           'Keep the Pico connected and the motor outputs unplugged.')
        self.reply(200, f"""<!doctype html><html><head><title>Mower PIN - local entry</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>body{{font:18px system-ui;max-width:560px;margin:60px auto;padding:24px;color:#193023;background:#f1f5f2}}input,button{{font:inherit;padding:12px;margin:12px 0}}button{{background:#245c3d;color:white;border:0;border-radius:6px}}small{{display:block;line-height:1.5}}</style></head>
<body><h1>Mower PIN</h1><p>Enter your four-digit PIN for the AM440 iQ.</p>
<form method="post" action="/{TOKEN}" autocomplete="off">
<input type="hidden" name="csrf" value="{FORM_TOKEN}">
<label for="pin">PIN</label><br><input id="pin" name="pin" type="password" inputmode="numeric" pattern="[0-9]{{4}}" maxlength="4" minlength="4" required autocomplete="off" autofocus><br>
<button type="submit">{button}</button></form>
<small>This form runs only on this PC. The PIN is sent once to your mower through Bluetooth and is not logged or saved by this tool.</small>
<p><small>{purpose}</small></p></body></html>""")

    def do_POST(self):
        # Embedded browsers can supply an opaque/missing Origin on form POST.
        # Authenticate the form with its separate, unguessable body token.
        if (not self.valid_host() or self.path != "/" + TOKEN
                or self.headers.get_content_type() != "application/x-www-form-urlencoded"):
            self.reply(403, "Request rejected; nothing submitted.")
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 192:
                raise ValueError()
            fields = parse_qs(self.rfile.read(size).decode("ascii"), strict_parsing=True)
            csrf = fields.get("csrf", [""])[0]
            if (set(fields) != {"pin", "csrf"} or len(fields["csrf"]) != 1
                    or not secrets.compare_digest(csrf, FORM_TOKEN)):
                self.reply(403, "Form expired or invalid; nothing submitted. Open the latest form link.")
                return
            pin = fields.get("pin", [""])[0]
            if len(fields["pin"]) != 1 or not re.fullmatch(r"[0-9]{4}", pin):
                raise ValueError()
        except (ValueError, UnicodeError):
            self.reply(400, "Four digits required; nothing submitted.")
            return
        with LOCK:
            if STATE["phase"] != "awaiting_local_input":
                self.reply(409, "This form has already been used. No additional attempt was made.")
                return
            STATE["phase"] = "helper_running"
            save_state()
            threading.Thread(target=execute, args=(pin,), daemon=False).start()
        pin = None
        fields.clear()
        self.reply(202, "<!doctype html><title>Mower check started</title><h1>Check started</h1><p>You can close this tab. Codex will report the result. Do not submit the PIN again.</p>")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--capture-state', type=Path)
    parser.add_argument('--defer-capture', action='store_true', help='Start the prepared adapter capture only after PIN entry')
    parser.add_argument('--tls-run', type=Path, help='Prepared private directory for the fixed local TLS trust test')
    args = parser.parse_args()
    if args.tls_run is not None:
        TLS_RUN = args.tls_run.resolve(strict=True)
        if (not TLS_RUN.is_relative_to((ROOT / 'private').resolve())
                or not (TLS_RUN / 'test-config.json').is_file() or args.capture_state or args.defer_capture):
            parser.error('TLS test requires its prepared private directory and no capture flags')
        REPORT = TLS_RUN / 'mower-report.json'
        STATE['report'] = str(REPORT)
        STATE['tlsRun'] = str(TLS_RUN)
    if args.capture_state is not None:
        CAPTURE_STATE = args.capture_state.resolve(strict=True)
        if not CAPTURE_STATE.is_relative_to((ROOT / 'private').resolve()):
            parser.error('Capture state must be in the private research directory')
        STATE['captureState'] = str(CAPTURE_STATE)
    if args.defer_capture:
        if CAPTURE_STATE is None or not (CAPTURE_STATE.parent / 'prepared-arm.json').is_file():
            parser.error('Deferred capture requires a prepared adapter capture')
        DEFER_CAPTURE = True
        STATE['deferredCapture'] = True
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    STATE.update(phase="awaiting_local_input", url=f"http://127.0.0.1:{server.server_port}/{TOKEN}")
    save_state()
    print(str(STATE_FILE), flush=True)
    server.serve_forever()
