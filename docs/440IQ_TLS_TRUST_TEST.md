# 440 iQ local TLS trust test

Prepared 2026-09-12 evening; private run `firmware-research/private/tls-trust-20260912-night/`.

## Purpose

Determine whether the mower accepts a self-signed certificate from a local
diagnostic server. A successful handshake would justify investigating a
forwarding proxy. Rejection would show that this simple interception route
does not work. Either result is distinct from obtaining firmware.

The exact Main 112.3 model documents `Fota.SetHost` (5296/4) and `GetHost`
(5296/5) at service level. SetHost applies to the next connection and does not
tear down an existing connection. The helper therefore requires the FOTA
connection to be disconnected before changing the setting.

## Bounded procedure

- Verify the paired mower is Main 112.3, its endpoint is exactly
  `fota.husqvarna.net:443`, and both automatic-install flags are off.
- Use the temporary hotspot with the mower as sole client. Allow only that
  client's IP to reach TCP 8443 at 192.168.51.1; remove the rule afterward.
- After owner PIN submission, start the local TLS listener, save original
  endpoint bytes, redirect to 192.168.51.1:8443, and verify readback.
- Log out of service access; use one owner PIN attempt and one update check.
- Observe TLS success or error. Retain at most 64 KiB from each of at most five
  accepted-client connections privately. Do not print requests or credentials.
  For HTTP requests, return a diagnostic 503 response. Supply no firmware and
  forward nothing to another host. The listener expires within 150 seconds.
- Restore the original endpoint in `finally`, verify readback, and log out.
  If the BLE connection fails during rollback, make one restoration-only
  reconnect; never repeat the PIN or update check.

The generated certificate covers the local IP and vendor hostname but has no
trusted issuer. No certificates are installed on the phone, PC or mower.
Rejection cannot distinguish chain validation from pinning or every possible
hostname policy. A failure to reach TCP is inconclusive about TLS trust.

## Recovery

`endpoint-rollback.json` is written before attempting the host change, including
when a write acknowledgement could be lost. `rollback-status.json` records
successful readback. If restoration fails, keep Bluetooth available and use:

```powershell
& firmware-research/tools/ble-venv/Scripts/python.exe firmware-research/ble_tls_trust_test.py --run firmware-research/private/tls-trust-20260912-night --restore-only
```

This mode only restores the known vendor endpoint and logs out; it does not
request another update or use a PIN. Do not reset the mower to recover the
endpoint setting. The test does not touch maps, flash, motors or safety inputs.

## Validation and status

Three offline tests passed, covering restoration after success, failed operator
check and lost write acknowledgement; refusing an unexpected original endpoint;
and distinguishing rejected versus accepted TLS certificates with loopback
clients. These are software checks, not proof of the mower's trust behavior.

Initial live read confirmed Main 112.3, FOTA Idle, no offered version, connection
disconnected and login level zero. The mower joined the temporary hotspot as
its sole client. The scoped firewall rule is ready; the local PIN form was
opened. The live test completed successfully as a diagnostic experiment:

- At 2026-09-13 01:16:00.490 UTC the mower connected to the local server.
- At 01:16:00.575 UTC it sent TLS alert `unknown_ca`; the handshake failed.
- No decrypted application request or firmware was obtained. This was one
  TCP connection and one owner-authorized check, with both install flags off.
- Six observations showed Idle, no offered version and connection status 1.
- Original endpoint readback was verified and final login level was zero.
  `rollback-status.json` records `restored: true`. The listener stopped at
  01:17:06 UTC. The helper exited with code zero.

This rules out the tested self-signed-certificate approach. It does not prove
pinning or that a certificate from a trusted public CA would be rejected after
SetHost. If the owner controls DNS for a domain, a DNS-validated certificate
could support a second local-only experiment. Domain control and DNS setup
remain required; no certificate authority request has been made.
