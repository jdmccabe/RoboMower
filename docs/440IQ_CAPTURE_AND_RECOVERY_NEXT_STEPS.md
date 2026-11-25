# 440 iQ: capture and recovery next steps

2026-09-12. **No compatible executable firmware package acquired; no firmware
installed.** This supersedes the earlier next-step recommendation. The owner
is considering board access again; the chassis remains closed.

## Recommendation

The controlled Wi-Fi experiment is complete. See the
[packet capture findings](440IQ_PACKET_CAPTURE_FINDINGS.md): encrypted traffic
was observed in both directions, but recordings have gaps and no firmware was
recovered. Evaluate a validated capture path or bounded TLS trust test next;
wait for the owner's return before PIN or physical steps.
Defer factory reset: our backups are readable, but a complete restore process
is unverified and reset is not an established firmware-reinstallation method.

| Option | Potential result | Unresolved limit |
| --- | --- | --- |
| Passive router/AP/hotspot capture | Actual endpoints, handshake, failures, transfer sizes | TLS may hide payload; cellular traffic bypasses capture |
| TLS interception | Requests, responses, possibly firmware | Mower must trust proxy, or we need session secrets |
| Board inspection/readback | Chip identities, debug access, possibly flash image | Pinout, voltage and read protection unknown |
| Factory reset | Test whether user configuration causes fault | Map loss; no assurance server offers firmware |

## New evidence

- Internet searches covered P21NA, 440 iQ, 5470181-06B / 112.3, firmware dumps,
  interception, workshop manuals and schematics. No credible compatible image
  found. Older G3 dumps and control projects do not establish compatibility.
  Husqvarna's research platform explicitly requires special firmware.
- The earlier PIN-authorized update check connected but offered no package.
  A repeat is useful only with new evidence collection or another changed condition.
- A PC TLS handshake to fota.husqvarna.net:443 succeeded: TLS 1.2,
  ECDHE-RSA-AES256-GCM-SHA384. No application bytes, serial or credentials sent.
  This is not a captured mower session and does not establish its certificate
  validation or negotiated cipher. Evidence: private/fota-tls-handshake-probe.json.
- A new unauthenticated BLE read verified Main 112.3 and Wifi.IsConnected=true.
  Evidence: private/ble-wifi-connected-20260912.json. Association alone does not
  prove the next FOTA request will use Wi-Fi rather than cellular.
- Exact protocol models expose Network TLS/certificate-validation controls,
  but require advanced access. Current service access is insufficient.
  Fota.SetHost is service-accessible, but redirection might fail certificate
  hostname checks. No host, TLS or trust settings changed.
- All 10 hashed resources in connect/private/backups/20260911T124010Z passed
  verification. Three work areas, zones, profiles and SVG remain useful records,
  but there is no verified complete upload/restore process.
- Also copied SiteManager/site0.cbor: 12,488 bytes, one valid CBOR document,
  Main 112.3 header and two attribute collections. SHA-256:
  57fde156c453d7033195c61516149426396804b3f88a1bf87b31ec8ce2ef6330.
  Saved as private/site0-pre-reset-investigation.cbor; transfer evidence in
  private/ble-site0-backup.json. This is native configuration evidence, not a
  tested restore image or full flash backup. Internal CRC semantics unverified.
- PC: Intel AX201 Wi-Fi adapter; gateway landing page identifies as Starlink.
  Router capture/export capability unverified. Windows Pktmon is installed,
  but status/filter queries failed with driver access denied. It requires an
  administrator session. This initial limitation was resolved for the completed
  experiment; see the findings report for remaining capture limitations.

## Bounded capture procedure

Execution update: `hotspot_status.ps1` verified this PC supports 2.4 GHz and
per-session hotspot configuration. `start_capture_hotspot.ps1` started the
temporary WPA2 AP without changing its persistent SSID/password. Windows
initially shut it off after five idle minutes; the helper now disables that
idle timeout for the bounded session and restores it on exit. An elevated
`capture_mower_packets.ps1` preflight verified Pktmon was not running and had
no filters. The recorder waits for a verified sole mower client and an explicit
arm file before capturing; it has a five-minute recording bound and a 25-minute
setup deadline. The PIN helper now checks capture age (30-180 seconds) before
login/check and records UTC timestamps. Five offline timing/traffic-gate cases
passed. Recording was subsequently deferred until PIN submission to remove the
short entry window. Three checks completed across recorder revisions, with no
offered version. The final recording observed encrypted traffic both ways but
was incomplete. The mower is back on home Wi-Fi, and the temporary hotspot and
PIN forms are closed. Private run evidence:
`firmware-research/private/capture-20260912-183159/`.

Wireshark 4.6.8 Portable was downloaded from the official site and extracted
locally; its Authenticode signature was valid for Wireshark Foundation. SHA-256:
d6cf5056586a0156c8634a9d9b3097e60a8dda408b889c9afc4445ec2b18d581.
TShark starts successfully. No packet-capture driver or system installation.

1. Prefer router/AP capture if available. Otherwise try Windows Mobile hotspot
   sharing the PC connection, with a dedicated temporary SSID and only the
   mower connected. Verify this adapter can run the hotspot. Retain original
   mower Wi-Fi settings so it can return afterward.
2. Confirm mower association and IP/MAC. Capture on the client-facing interface
   or all NICs with its IP filter. An unrelated PC on the same Wi-Fi does not
   normally see the mower's unicast traffic. Cellular fallback makes an empty
   Wi-Fi trace inconclusive.
3. Use an administrator terminal to inspect Pktmon status and filters first.
   Do not interrupt another capture or clear existing filters. Proceed only
   if no capture is running and no filters exist. Add one uniquely named mower
   filter and use new private output filenames. This installed Pktmon version
   only supports removing all filters, so an initially empty filter set matters.
4. Capture a 30-second baseline. Verify automatic-install flags remain false.
   Reuse the existing local PIN helper for one CheckForUpdate, with BLE status
   recorded alongside packets. Keep mower stopped; do not request installation.
5. Stop after about 2 minutes, at most 5 minutes if useful activity continues.
   Convert to PCAPNG and hash outputs. Recheck the filter list; clear it only
   if it still contains solely this experiment's filter. Return the mower to
   its original Wi-Fi afterward.
6. Inspect DNS, actual endpoints, TLS handshake/alerts, retries/resets and byte
   counts. Distinguish transport failure from a small successful response and
   a package transfer. Capturing cannot create an update the server doesn't offer.

Historical example commands, **not executed as written**. The completed run used
the helper and adapter-specific approach documented in the findings report;
the filter approach below did not establish complete capture. Replace the placeholder with the verified
mower IP; check status/filters before starting. Stop only this experiment's capture.

```powershell
pktmon status
pktmon filter list
pktmon filter add MowerFota20260912 -i <MOWER_IP>
pktmon start --capture --comp nics --pkt-size 0 --file-size 64 --log-mode circular --file-name F:\repos\RoboMower\firmware-research\private\mower-fota-capture.etl
# Single bounded update check, then:
pktmon stop
pktmon etl2pcap F:\repos\RoboMower\firmware-research\private\mower-fota-capture.etl --out F:\repos\RoboMower\firmware-research\private\mower-fota-capture.pcapng
pktmon filter list
# Only if the sole filter is MowerFota20260912:
pktmon filter remove
```

Captures remain private because they can contain identifiers or authentication
material. No ARP spoofing or TLS proxy is needed for the first experiment.

## Interception, board access and installation

A forwarding proxy can relay encrypted bytes without decrypting them. A TLS
intercepting proxy must be accepted by the mower. Installing a certificate on
the Android phone does not change the mower's trust for its direct connection.
Android Bluetooth HCI logs can explain phone-to-mower commands, but need not
contain the separate Wi-Fi/cellular firmware transfer. PC browser TLS secrets
cannot decrypt a separate mower session.

If capture confirms TLS and no accessible package, investigate its trust
implementation or physical debug access. The ESP32-S3 label identifies a
communication module, not the main navigation CPU. Obtain PCB and chip
markings before choosing tools; establish voltage, ground and pinout before
wiring. Read security state where supported. Do not erase, unlock protection,
burn eFuses or flash experimentally. Secure boot/flash encryption can prevent
usable readout. An inter-board bus might carry plaintext after TLS ends, but
this must be measured; package content may remain encrypted or signed.

A complete dump is not automatically an installable package. Before installing,
establish exact board compatibility, signature/container checks, installer
sequence, stable power and recovery path. Preserve calibration and configuration.
Extracted vendor installer APIs are leads, not a validated flash procedure.

## Sources

- [Husqvarna FOTA behavior](https://us-support.husqvarna.com/en/automower/KA-01099)
- [Husqvarna reset behavior](https://www.husqvarna.com/uk/support/husqvarna-self-service/how-to-restart-or-reset-your-automower-robotic-lawn-mower-ka-01096/)
- [Husqvarna research platform limitations](https://github.com/HusqvarnaResearch/hrp)
- [Wireshark TLS decryption requirements](https://wiki.wireshark.org/TLS)
- [Wireshark capture placement](https://wiki.wireshark.org/capturesetup/Ethernet)
- [Windows Mobile hotspot](https://support.microsoft.com/en-us/windows/experience/connectivity-networking/use-your-windows-device-as-a-mobile-hotspot)
- [Pktmon command reference](https://learn.microsoft.com/en-us/windows-server/networking/technologies/pktmon/pktmon-syntax)
- [ESP32-S3 security features](https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/security/security.html)
- [Android/BLE reverse engineering](https://www.alistair23.me/2024/01/06/reverse-engineering-automower-ble/)
