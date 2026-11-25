"""Dedicated, bounded HTTP collector; start only after owner approves Cloudflare processing.

No workspace serving, PIN handling, forwarding, or firmware content. Only 503
responses and a random health token. Saved requests stay in the private run.
"""
import argparse
import json
import re
import secrets
import subprocess
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from ble_tls_trust_test import ROOT, save


def launch(run, executable):
    run = run.resolve(strict=True)
    if not run.is_relative_to((ROOT / 'private').resolve()) or (run / 'tunnel-state.json').exists():
        raise ValueError('New private run required')
    health = secrets.token_urlsafe(24)
    lock = threading.Lock()
    counter = [0]

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def handle_one_request(self):
            self.connection.settimeout(10)
            return super().handle_one_request()

        def respond(self, status, body=b''):
            self.send_response(status)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Connection', 'close')
            self.end_headers()
            self.wfile.write(body)
            self.close_connection = True

        def collect(self):
            if self.command == 'GET' and self.path == '/health/' + health:
                self.respond(200, health.encode())
                return
            if not (run / 'capture-armed').exists():
                self.respond(503)
                return
            with lock:
                if counter[0] >= 5:
                    self.respond(503)
                    return
                counter[0] += 1
                index = counter[0]
            body = bytearray()
            try:
                if self.headers.get('Transfer-Encoding', '').lower() == 'chunked':
                    while True:
                        size = int(self.rfile.readline(100).strip().split(b';')[0], 16)
                        if size == 0:
                            break
                        if size < 0 or len(body) + size > 65536:
                            raise ValueError('body limit')
                        chunk = self.rfile.read(size)
                        if len(chunk) != size or self.rfile.read(2) != b'\r\n':
                            raise ValueError('invalid chunk')
                        body.extend(chunk)
                else:
                    size = int(self.headers.get('Content-Length', '0'))
                    if not 0 <= size <= 65536:
                        raise ValueError('body limit')
                    body.extend(self.rfile.read(size))
                    if len(body) != size:
                        raise ValueError('incomplete body')
                (run / f'request-{index}.bin').write_bytes(body)
                save(run / f'request-{index}.json', dict(utc=datetime.now(timezone.utc).isoformat(),
                    method=self.command, path=self.path, headers=list(self.headers.items()), bytes=len(body)))
                self.respond(503)
            except (ValueError, OSError):
                self.respond(400)

        do_GET = do_POST = do_PUT = do_HEAD = do_PATCH = collect

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    server.daemon_threads = True
    worker = threading.Thread(target=server.serve_forever)
    worker.start()
    (run / 'empty-config.yml').write_text('{}\n')
    log = (run / 'cloudflared.log').open('x', encoding='utf-8')
    process = None
    state = {'phase': 'starting', 'health_token': health, 'local_port': server.server_port}
    save(run / 'tunnel-state.json', state)
    try:
        process = subprocess.Popen([str(executable), 'tunnel', '--config', str(run / 'empty-config.yml'),
            '--no-autoupdate', '--url', f'http://127.0.0.1:{server.server_port}', '--protocol', 'http2'],
            stdout=log, stderr=log, creationflags=subprocess.CREATE_NO_WINDOW)
        state['pid'] = process.pid
        deadline = time.monotonic() + 1200
        while time.monotonic() < deadline and not (run / 'stop-tunnel').exists():
            if process.poll() is not None:
                raise RuntimeError('Tunnel process exited; inspect private log')
            if state['phase'] == 'starting':
                content = (run / 'cloudflared.log').read_text(encoding='utf-8', errors='replace')
                match = re.search(r'https://([a-z0-9]+(?:-[a-z0-9]+)*\.trycloudflare\.com)', content)
                if match and 'Registered tunnel connection' in content:
                    state.update(phase='ready', hostname=match.group(1))
                    save(run / 'test-config.json', {'mode': 'quick-tunnel', 'hostname': match.group(1)})
                    save(run / 'tunnel-state.json', state)
            time.sleep(1)
    except Exception as error:
        state['error'] = str(error)
    finally:
        if process and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        server.shutdown()
        server.server_close()
        worker.join(10)
        log.close()
        state['phase'] = 'stopped'
        save(run / 'tunnel-state.json', state)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', type=Path, required=True)
    parser.add_argument('--executable', type=Path, required=True)
    args = parser.parse_args()
    launch(args.run, args.executable)
