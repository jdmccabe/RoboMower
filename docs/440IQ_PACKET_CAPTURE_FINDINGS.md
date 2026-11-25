# 440 iQ packet capture findings

Investigation date: 2026-09-12 local / 2026-09-13 UTC.
**No executable firmware package acquired or installed.**

## Capture method and verification limits

The PC can host a temporary 2.4 GHz WPA2 network while sharing its normal
Wi-Fi connection. Windows per-session tethering preserves the persistent
hotspot configuration. Its five-minute idle shutdown must be disabled for the
experiment and restored afterward; the helper bounds the whole session to
30 minutes. The owner requested the simple temporary password in the private
connection-details file.

The mower joined as `husqvarna-amc`. Its Bluetooth Wi-Fi status independently
confirmed the temporary SSID. Capture runs are kept private under
`firmware-research/private/capture-20260912-183159/`.

Use **only the verified Microsoft Wi-Fi Direct hotspot adapter**, with no
Pktmon packet filter. Confirm the mower is its sole client first. Resolve the
Pktmon component by interface GUID, not by a remembered numeric ID.

Pktmon exports this adapter's native IEEE 802.11 frames under an Ethernet
encapsulation label. Preserve the original PCAPNG, then create a separate
analysis copy with:

```powershell
editcap -T ieee-802-11 mower.pcapng mower-wifi.pcapng
```

The adapter-only test captured both ICMP echo requests and replies and decoded
them correctly after that metadata correction. This establishes the capture
path; it does not establish lossless recording or that firmware was transferred.

## Earlier attempts and their limits

1. MAC filter plus NIC capture: zero packets. The owner's PIN login and one
   update check succeeded, but that recording provides no network evidence.
2. Mower-IP filter across all components: 230 packet records, including copies
   at multiple Windows layers. A mower ClientHello names `fota.husqvarna.net`
   and targets port 443. Later client records contain encrypted application
   data. The mower acknowledges server bytes missing from this recording.
   Post-NAT client copies also appear, so filtering early in Windows' NAT path
   is a plausible explanation for omitted return traffic. Do not interpret
   those omissions as server failure, retransmission counts, or packet loss.
3. Adapter-only passive test: 17 records, including both directions of the
   diagnostic pings. No update request was sent during this test.
4. First adapter-only update window: 29 records; no PIN was entered and no
   update check was sent. The bounded recorder stopped automatically.

For all three successful PIN/check runs, both automatic-install flags were false,
the check was accepted, six observations reported Idle / Connected with no
offered version, and logout returned level zero. They did not install firmware.
The later unsubmitted form did not make another PIN attempt.

## Removing the PIN-entry timing problem

The prepared recorder now waits idle. `local_pin_form.py --defer-capture`
starts that specific prepared capture only after the owner enters the PIN.
It verifies the sole mower client's target, sends one diagnostic ping, checks
both-direction packet counters, and records a 30-second baseline before
launching the existing PIN/check helper. The PIN remains in memory/stdin only.
Only one form submission is accepted. No generic elevated command service is
created, and recording remains limited to five minutes.

Validation: five offline capture-window/traffic-gate cases passed. A simulated
deferred sequence verified arming, one diagnostic ping, positive counters and
the ready transition without any hardware or PIN transmission. The live
deferred recording subsequently completed, as recorded below.

## Final deferred recording

The owner submitted the PIN before recording started. The helper verified
traffic, waited for the baseline, and sent one update check. All times below
are UTC on 2026-09-13:

- Recording started at 00:15:01.696 and stopped at 00:17:23.805.
- Check sent at 00:15:43.716; accepted. Both installation flags remained false.
- Six observations through 00:16:46 reported Idle / Connected, with no offered
  version. Logout returned level zero; the helper completed without error.
- Evidence: `firmware-research/private/operator-check-20260913T001431813917Z.json`
  and `capture-20260912-183159/deferred-fota/` under the same private directory.

The final PCAP contains only 14 records, seven in each direction between the
mower and 13.80.150.90:443. Eleven contain TLS application data. The earlier
ClientHello identified this endpoint as `fota.husqvarna.net`. TLS record version
0x0303 alone does not establish the negotiated version or cipher; no complete
handshake or ServerHello was captured in this final recording.

TCP sequence gaps and acknowledgements of unseen bytes show that the recording
is incomplete. Adapter counters were much higher than the saved record count.
The raw ETL also contains only 14 packet events, so relabeling or decoding the
PCAP cannot recover the omitted frames. Pktmon's "No events lost" message does
not prove that every network packet was logged. The cause of these omissions
remains unresolved. Do not infer total transfer size, network packet loss or
the server's application response from this sparse trace.

SHA-256:

| Final capture file | Hash |
| --- | --- |
| Original `mower.pcapng` | `a258f982a074bbe0bd31ee6b3452522abf69f02a81eed8b04f76cba6b5dfa296` |
| Relabeled `mower-wifi.pcapng` | `41d87a92b32f3afbb4af8d65db1fedef1d14e92b618f30b136d782e941154358` |

## Cleanup and pause

The owner confirmed the mower was back on home Wi-Fi. The temporary hotspot
stopped successfully at 00:21:26 UTC; its idle timeout was restored and the
persistent hotspot configuration was preserved. Live status confirmed Off and
zero clients. Capture workers completed, and no listeners remained on the known
PIN-form ports. No PIN was retained. The owner is unavailable; wait for their
return before any further step requiring a PIN or physical assistance.

## Interpretation so far

We can observe the real FOTA connection. The partial update trace supports TLS
use and progression to encrypted application traffic; it does not provide the
server's full handshake, negotiated cipher, certificate-validation policy, or
decrypted requests. No firmware payload or download URL has been extracted.
These results do not establish why mowing is blocked.

Another unchanged update check is unlikely to help. A complete trace would need
a separately validated capture path, such as router/AP capture or a different
capture driver. A bounded TLS trust/interception test is another candidate:
the service model exposes Fota.SetHost, but proxy acceptance is unproven and
the original endpoint must be preserved for rollback. No endpoint or trust
setting has been changed. A capture alone does not supply TLS session secrets
or make the server offer firmware. Factory reset, board access and firmware
installation have not been performed. No validated installation path exists.
