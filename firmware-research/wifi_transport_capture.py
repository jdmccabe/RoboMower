"""One passive LAN connection test, with original FOTA endpoint restoration.

The TCP server receives bounded data and sends no bytes or firmware. The PIN
stays on the existing local-form-to-Bluetooth path. No flash/install command.
"""
import argparse
import asyncio
from datetime import datetime, timezone
import ipaddress
import json
from pathlib import Path
import re
import socket
import struct
import sys
import threading
import time

from bleak import BleakClient, BleakScanner
from ble_service_read import service_key
from ble_status import READ
from ble_tls_trust_test import TrustSession, save
from wifi_transport_host import CANDIDATE_SHA

ROOT = Path(__file__).resolve().parent
ADDRESS = "02:00:00:00:00:01"


def private_ipv4(text):
    address = ipaddress.IPv4Address(text)
    if str(address) != text or not any(address in ipaddress.ip_network(net) for net in
                                      ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")):
        raise ValueError("Canonical RFC1918 IPv4 address required")
    return text


class RawServer:
    def __init__(self, run, bind, port, client_ip=None, seconds=120):
        self.run, self.bind, self.port = Path(run), bind, port
        self.client_ip, self.seconds = client_ip, seconds
        self.stop, self.ready = threading.Event(), threading.Event()
        self.error, self.events = None, []

    def record(self, **event):
        self.events.append(dict(utc=datetime.now(timezone.utc).isoformat(), **event))
        save(self.run / "tcp-events.json", self.events)

    def serve(self):
        try:
            with socket.socket() as listener:
                listener.bind((self.bind, self.port))
                self.port = listener.getsockname()[1]
                listener.listen(3)
                listener.settimeout(0.5)
                self.record(event="listening", address=self.bind, port=self.port)
                self.ready.set()
                deadline = time.monotonic() + self.seconds
                attempts = 0
                while not self.stop.is_set() and time.monotonic() < deadline and attempts < 3:
                    try:
                        conn, peer = listener.accept()
                    except socket.timeout:
                        continue
                    with conn:
                        if self.client_ip is not None and peer[0] != self.client_ip:
                            continue
                        attempts += 1
                        self.record(event="tcp_connected", peer=peer[0], attempt=attempts)
                        conn.settimeout(0.5)
                        received = bytearray()
                        end = min(deadline, time.monotonic() + 10)
                        try:
                            while len(received) < 65536 and time.monotonic() < end and not self.stop.is_set():
                                try:
                                    chunk = conn.recv(min(4096, 65536 - len(received)))
                                except socket.timeout:
                                    continue
                                if not chunk:
                                    break
                                received.extend(chunk)
                        except OSError as error:
                            self.record(event="receive_error", error=str(error))
                        if received:
                            with (self.run / f"request-{attempts}.bin").open("xb") as output:
                                output.write(received)
                        self.record(event="application_bytes", count=len(received), attempt=attempts)
                        # Deliberately no send/sendall and no update advertisement.
        except Exception as error:
            self.error = str(error)
            self.record(event="server_error", error=self.error)
        finally:
            self.ready.set()
            self.record(event="server_stopped")


async def connect_run(run, key, target, pin=None, restore_only=False):
    device = await BleakScanner.find_device_by_address(ADDRESS, timeout=10)
    if device is None:
        raise RuntimeError("Mower not found")
    async with BleakClient(device, timeout=15, pair=False) as client:
        session = TrustSession(client)
        session.target = target
        await client.start_notify(READ, session.receive)
        try:
            await asyncio.sleep(5)
            await session.read_status(queries=(("node_version", 96, 0),))
            if session.report["queries"][0].get("text") != "40.16_Main-App-P21NA_112.3":
                raise RuntimeError("Unexpected firmware identity")
            if restore_only:
                await session.restore(key, run)
            else:
                await session.experiment(key, pin, run)
        finally:
            await session.close_link()
            await client.stop_notify(READ)
            save(run / ("restore-report.json" if restore_only else "mower-report.json"),
                 {k: v for k, v in session.report.items() if k not in ("sent_packets", "received_chunks")})


async def main(run, pin, restore_only=False, server_class=RawServer):
    run = run.resolve(strict=True)
    if not run.is_relative_to((ROOT / "private").resolve()):
        raise ValueError("Prepared private directory required")
    config = json.loads((run / "test-config.json").read_text(encoding="utf-8-sig"))
    if config.get("mode") != "private-lan":
        raise ValueError("Wrong experiment mode")
    bind = private_ipv4(config["bind"])
    port = config["port"]
    if not isinstance(port, int) or not 1024 <= port <= 65535:
        raise ValueError("Invalid diagnostic port")
    target = bind.encode("ascii").ljust(100, b"\0") + struct.pack("<H", port)
    key = service_key(ROOT / "private/tif-decompiled/TifBase.Robotics.MowerInterface.G4/Security.cs")
    if restore_only:
        return await connect_run(run, key, target, restore_only=True)
    install_path = Path(config["installation_result"]).resolve(strict=True)
    if not install_path.is_relative_to((ROOT / "private/wireless-update-20261024").resolve()):
        raise ValueError("Wrong installation evidence directory")
    install = json.loads(install_path.read_text())
    if (install.get("status") != "TRANSPORT_CANDIDATE_INSTALLED_SCREEN_CHECK_PENDING"
            or not install.get("owner_screen_normal")
            or install.get("verified_readbacks", {}).get("candidate-after-boot.bin") != CANDIDATE_SHA):
        raise RuntimeError("Verified candidate installation and owner screen check required")
    firewall = json.loads((run / "firewall-state.json").read_text(encoding="utf-8-sig"))
    if firewall.get("phase") != "ready" or (run / "stop-firewall").exists():
        raise RuntimeError("Scoped firewall rule is not ready")
    if (run / "mower-report.json").exists() or (run / "endpoint-rollback.json").exists():
        raise RuntimeError("New test run required; do not repeat a PIN/check")
    server = server_class(run, bind, port, config.get("client_ip"))
    worker = threading.Thread(target=server.serve)
    worker.start()
    await asyncio.to_thread(server.ready.wait, 10)
    try:
        if not server.ready.is_set() or server.error:
            raise RuntimeError("Passive local recorder did not start")
        await connect_run(run, key, target, pin)
    except Exception as error:
        save(run / "test-error.json", {"error": str(error)})
        if (run / "endpoint-rollback.json").exists() and not (run / "rollback-status.json").exists():
            await connect_run(run, key, target, restore_only=True)
    finally:
        server.stop.set()
        await asyncio.to_thread(worker.join, 12)
        (run / "stop-firewall").touch()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--restore-only", action="store_true")
    args = parser.parse_args()
    pin = None
    if not args.restore_only:
        text = sys.stdin.readline().strip()
        if not re.fullmatch(r"[0-9]{4}", text):
            parser.error("Four-digit PIN required through local stdin")
        pin = int(text)
        del text
    asyncio.run(main(args.run, pin, args.restore_only))
