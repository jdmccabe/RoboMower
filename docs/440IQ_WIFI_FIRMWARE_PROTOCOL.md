# 440 iQ owner firmware update protocol

Updated November 18, 2026. Main application `40.16_Main-App-P21NA_112.3`,
STM32F469NIH6, 2 MiB internal flash. Addresses and formats below were inspected
in this exact firmware. Other versions and other boards require fresh analysis.

## What works

November25 transfer correction (host-only): the protected exact restore pair
may already exist from a previous diagnostic. The original absent-files-only
uploader correctly refused it before creating files or sending a stage/restart.
`logging_retry_retained_host.py` uses `owner_retained_pair_transfer.py` to read
both specifically pinned restore files through exact byte comparison, EOF and
close before creating the absent diagnostic pair. All four files must still
be verified before staging. It never overwrites, appends or deletes retained
files; uncertainty still stops the transaction. The original signed firmware
release is reused unchanged, with a separate host-source/test evidence binding.
On November25 this path read the retained pair through EOF, uploaded/read back
only the new pair, then acknowledged one signed stage and normal owner restart.
The first post-restart BLE connection timed out. A separate public observation
matched all128 diagnostic blocks, completed the stable-minute checks and retired
the owned installer header. Exact baseline restoration and owner screen review
are still pending; this is not continuous logging or field-delivery acceptance.

November24 preparation: a retry-state logging diagnostic and exact current
logging-image restore are offline-qualified and owner-signed, but uninstalled.
They retain this protocol's ordinary owner authentication, signed-package,
identity/image, power/state and one-shot activation guards. The existing5/23
worker skips sector5 because its bytes are unchanged; only sector23 changes.
No new RPC or encryption is added. This preparation does not extend the live
qualification claims below. See the [retry diagnostic protocol](440IQ_ONBOARD_LOGGING.md#retry-diagnostic-protocol-not-yet-tested-on-the-mower).

An owner-signed, fixed two-sector diagnostic update and its exact restore both
completed with the Pico physically disconnected, including its ground and SWD
leads. All 128 non-overlapping 16 KiB flash fingerprints matched the expected
complete image before and after each installation. Startup checks, installer
invalidation and the owner's responsive-home-screen checks passed.

**Wi-Fi delivers files; Bluetooth controls activation and reads verification.**
The detached tests reused the byte-identical files previously uploaded over
Wi-Fi, with fresh full Bluetooth file readback before each activation. A new
detached upload was not repeated. This is not a Wi-Fi-only management interface.

| Image | Full internal-flash SHA-256 |
| --- | --- |
| Factory backup | `5f65b6dc6e3952d911c55f69ef4deac486330fe10622400ca70f72af3d375ea9` |
| Current owner-enabled baseline | `0ec500488b7d636d635343cae0c2ccfb9d771582010e3ca7a86fb71c8a28ba45` |
| Qualified diagnostic | `5cc60abdd609f8dc076a9eb84d97fa20a8cc007a72c069f148492f4f264ce81c` |

The diagnostic changes `Random.c` to `Random.C` at `0x08040157`, with updated
application/footer checksums. It does not fix the mowing lockup. The restore
returns to the owner-enabled baseline, not the factory image.

This is a device-specific research implementation, not an installer release.
The tools deliberately reject other identities, images, evidence and used
activation claims. Do not change those checks to make another mower pass.

November 1 follow-up: a complete 192 KiB direct Bluetooth file roundtrip passed
at login level 0, without a PIN, endpoint change or firewall rule. This provides
an alternative delivery transport that avoids the operator-authenticated Wi-Fi
connection request. The actual 266240-byte signed firmware worker and its256-byte
signature subsequently passed Bluetooth delivery/readback to temporary copy names
under service authentication, with no operator PIN. The copies were removed and
all128 pre/post flash fingerprints matched. Normal restart and known-address
service reconnection also passed without local keypad login. These access tests
were followed by a complete fixed diagnostic installation and exact baseline
restore without PIN entry or the Pico, using the cached signed files. All 128
pre/post fingerprints matched for each installation; both owned installers were
retired and logout was verified. The owner explicitly approved the assembled
mower in a safe space with motor motion permitted. See
[update access without keypad visits](440IQ_UNATTENDED_UPDATE_ACCESS.md#full-installation-without-pin-or-pico)
for the separate physical setup, source seals, one-shot claims and scope limits.

## Initial access and installing without solder

The first modification on our mower used physical SWD access and verified full
backups. Three installed extensions enable the wireless route:

1. A LAN-only TLS policy exception for backend 1 and a canonical RFC1918 IPv4
   address. Vendor DNS names, other backends and failed host lookups retain the
   original TLS policy. Hook `0x0806FCEE`, helper `0x081AF180`.
2. An owner public key selected only for exact names `cxu-<16 lower hex>.bin`.
   Ordinary vendor packages keep RSA key 7. File read errors must fail closed.
3. A read-only internal-flash SHA-256 extension in the file-checksum handler,
   hook `0x081A5ADC`, helper `0x081AF600`.

A stock mower does not already trust our owner key. Knowing the PIN or the
service-login key does not provide the separate vendor installer signing key.
The tested stock USB/Bluetooth flash reads were denied, and the local/tunnel
TLS interception attempts did not acquire a firmware package. No software-only
stock-to-owner bootstrap is established. Factory reset is not such a bootstrap.

**Soldering is not inherently required for SWD.** A supported, insulated pogo-pin
fixture or temporary spring contacts could reach the same verified pads. This
is an engineering option, not a tested accessory or pinout recommendation.
Pad coating, alignment, strain relief, signal integrity and access behind the
plastic sheet still need resolving. Opening and resealing the chassis would
still be required. No ready-made fixture has been qualified on this board.
Once bootstrapped, the accepted fixed patch/restore needs no probe.

See [board evidence](440IQ_BOARD_INSPECTION_NEXT_STEP.md) and
[backup/programming](440IQ_FIRMWARE_BACKUP_AND_PROGRAMMING.md) before physical
access. The A-J markings are our photo labels, not an industry-standard header.

## Transport and framing

The mower makes an **outbound TCP connection** to a temporary PC listener on the
same trusted LAN. It is raw TIF framing, not HTTP, HTTPS or an uploaded ZIP API.
No phone rooting, cloud tunnel or Internet-facing server is needed for this path.
The scoped Windows firewall rule accepts only the observed mower IP. Bind to a
specific private LAN IP and temporary port, not every interface.

The BLE owner session temporarily changes backend 1's server to that IP/port,
requests a FOTA connection and restores the exact saved endpoint afterward.
The saved vendor endpoint in this investigation was `fota.husqvarna.net:443`.
The transfer session uses one owner PIN authentication. Other service operations
use a separate challenge-response service login; PIN and signing key are distinct.
PIN values are passed only through the one-use masked local form/stdin, never
arguments or evidence files. Do not log authentication frames.

That PIN requirement belongs to the Wi-Fi connection-initiation flow, not the
signed installer itself. The now-qualified PIN-free installation path uses
Bluetooth service authentication and byte-identical cached signed packages;
direct Bluetooth package delivery was independently verified. It does not change
`5296/8` authorization or establish a new PIN-free Wi-Fi upload. No PIN-bypass
firmware is needed for the tested service-level installation path.

The BLE control RPCs used by this route are:

| RPC | Purpose |
| --- | --- |
| `4664/22` | Read attempt counters before authentication; no guessing/retry |
| `4664/10` with `02` | Service key-2 challenge: key ID:u32 plus 32 challenge bytes |
| `4664/11` | Submit RSA-2048 PKCS#1 v1.5 SHA-256 challenge signature; require accepted byte 1 |
| `4664/0` | Read current link login level; require 2 after service login |
| `5296/5`, `5296/4` | Get/set backend host: 100-byte NUL-padded ASCII host plus port:u16 |
| `4664/15` | Log out before owner authentication and on final cleanup |
| `4664/4` | One owner PIN entry as uint16; require operator/advanced level afterward |
| `5296/8` | Request download/update check to initiate the outbound LAN connection |
| `5296/6`, `5296/7` | Read FOTA state and connection status |
| `5296/31`, `5296/38` | Read automatic-install and apply flags; require both 0 |

Service challenge signing material is an excluded local vendor analysis input,
not the owner's update-signing key. Recovering a login key did not give us the
vendor package-signing private key. No private key material is documented here.

All multibyte integers below are little-endian unless stated otherwise.

| Frame bytes | Meaning |
| --- | --- |
| 0-1 | `02 FD` start |
| 2-3 | Length of payload plus 8; full frame length is this value plus 4 |
| 4-7 | Link/channel ID, uint32 |
| 8 | Link-control flag, 0 for control or 1 for linked RPC |
| 9 | CRC-8 of bytes 1-8 |
| 10 onward | Payload |
| Penultimate | CRC-8 of bytes 1 through end of payload, including header CRC |
| Last | `03` end |

CRC starts at zero, reflected polynomial `0x8C`; see `ble_status.crc/frame`.
TCP can split/coalesce frames arbitrarily. `wifi_link_probe.FrameStream` buffers,
validates length/checksums and rejects malformed input. For BLE, notification
reassembly and request transaction matching are in `ble_status.Session`.

Handshake, implemented by `wifi_link_probe.VersionConversation`:

1. Mower sends unlinked channel 0 payload `00 || linkId:u32`.
2. PC replies unlinked channel 0 `01 01 || linkId:u32`, then unlinked on linkId
   `08 01` to select the inspected TIF protocol.
3. Accept `09 01 01` on that link. If channel 0 requests packet size with
   `1C || linkId:u32`, answer once with `1D || linkId:u32 || 2048:u32`.
4. Read version with linked payload `00 || transaction:u8 || 96:u16 || 0:u16 ||
   0:u16`. Require the exact Main version. The transfer also checks mower identity
   before any file operation.

Normal RPC request payload:
`00 || transaction:u8 || family:u16 || command:u16 || argumentLength:u16 || arguments`.
Response payload:
`01 || sameTransaction:u8 || family:u16 || command:u16 || result:u8 ||
dataLength:u16 || data`.
Require matching link, transaction, operation, length, frame CRCs and result 0.
Allocate a fresh transaction for each request; a duplicate old reply is not an
acknowledgement. `Session.exchange` already allocates one; do not do it twice.

## File delivery

The accepted transfer uses three bounded connections: complete firmware
fingerprints, diagnostic package plus signature, restore package plus signature.
The initial 10-second between-round wait rejected an otherwise completed transfer;
the observed native reconnect took about 14 seconds. The revised helper waits up
to 60 seconds while checking native state. The retained failed run was not erased.

| RPC family/command | Arguments and expected successful response |
| --- | --- |
| `4826/0` FileSystem available | Empty; `01` |
| `4826/1` volumes | Empty; `01 00 00 00 00` |
| `4956/0` capacity | Volume `00`; 28 bytes, `<6Ii>`; check native retval and free space |
| `4826/26` maximum write payload | Empty; uint32; observed limit 2018 |
| `4826/11,13,12` filtered listing | Open with `00 || path || NUL`, next/close with 4-byte handle; end result 1 with no data |
| `4826/2` create/write open | `00 00 01 01 01 || path || NUL`; 4-byte handle |
| `4826/5` write | `handle || count:u32 || bytes`; exact acknowledged count:u32 |
| `4826/3` close | Handle; empty |
| `4826/2` read open | `00 01 00 00 00 || path || NUL`; 4-byte handle |
| `4826/4` read | `handle || count:u32`; returnedCount:u32 followed by exactly those bytes |

Check absent filenames, sufficient capacity and actual maximum payload before
creating anything. Use chunks of at most `min(1800, nativeLimit)`. Close each
file explicitly. Read every byte back and read one more byte to prove EOF; do
not treat a successful send or size alone as verification. An independent BLE
session verified all four complete files after the Wi-Fi transfers.

November18 storage follow-up: the root inventory contained8,706,048 bytes of
unique owner test packages/signatures. Native logs reported `SPIFFS_ERR_FULL`
for logs, settings and temporary exports. A pilot removed only eight obsolete
uploads after owner-signature, local-backup and remote-SHA256 checks. Fresh
inventory verified absence; used bytes dropped953,160 and free blocks1->4.
This is cleanup evidence, **not installation headroom**: the earlier4-block
admission already failed for a firmware transfer. Do not reuse that threshold
as proof that another package pair fits. Future delivery needs a conservative
erased-block budget for its exact files and normal mower writes, plus bounded
retention of obsolete owner uploads after verified installer retirement.
No map/profile/vendor files, format or GC settings belong in that cleanup.
[Verified pilot cleanup](verification/owner-upload-storage-cleanup-live-2026-11-18.json)

The read-only file checker permits FOTA state 1 (Idle), connection 0 (not
connected) **or 2 (connected)**, and automatic/apply flags 0. Programming is
stricter: connection must be 0. A denied getter is unknown, never a zero setting.

## Observing a restart

November19 ordinary-reset qualification released the old physical BLE client
after the single reset transmission and opened a fresh uncached client promptly.
Reusing the old transport had produced Main-link timeouts. A delayed follow-up
then spanned standby and a later wake, which is not the same observation window.
The fresh-transport control captured one Main start, its own stable minute,
complete saved logs and128 matching fingerprints before and after.

Do not send another reset on a lost acknowledgement, or issue further Main RPCs
on the obsolete link. Only read-only connection attempts may repeat before any
logging-enable transmission; do not enable a second stream after an uncertain
enable. Compare the current run's before/after directory entries, including a
zero-byte placeholder that becomes nonempty. Historical authentication counters
and stable-minute readings are reference data, not current admission evidence.

This qualifies ordinary startup on the baseline, not a new firmware image or
any old failed C1/restore window. The qualified flash installer still requires
native `TheftProtection.GetStopProtectionEnabled` false. Its official setter is
`4736/2` with one Boolean and Operator/Advanced access; PIN-free Service login
does not supply that role. The owner must save the existing app setting before
using that installer path. No installer guard was relaxed here.
[Fresh-transport evidence](verification/physical-reconnect-startup-live-2026-11-19.json)

The owner subsequently saved Require PIN off. A separate normal-restart
control verified that it persists without keypad entry, with one Main start,
its own stable minute and128 matching before/after fingerprints. This does
not install or qualify C1. Local result commits now tolerate brief Windows
reader sharing conflicts by retrying only the final rename of identical
already-written bytes. That local retry must never repeat a mower command.
[PIN-off persistence](verification/pin-off-startup-live-2026-11-19.json)

## Signature and staged RAM installer

After the November19 read/listing stops, a separate fixed cleanup recovered
2,153,736 used bytes by removing16 obsolete signed-owner files. Their hashes
matched verified local archives; fresh root enumeration found all16 absent
and all8 current accepted/C1 files present. Free blocks rose to10. That is
cache-recovery evidence, not an upload-capacity qualification. A new install
experiment must keep exact source readback and cover directory as well as
data-read delays; the consumed install drivers remain unusable.
[Cleanup evidence](verification/owner-cache-headroom-live-2026-11-19.json)

One public read exposed a complete matching response arriving after the10s
host limit (14.69s between notifications). A subsequent full512-byte-chunk
read passed, but had no slow response, so the underlying delay remains
unexplained. The bounded-wait experiment preserves all request bytes and
transaction matching, changes storage read waits to60s and declared Service
auth waits to30s, and retains stage90s. It never retransmits. That installer
still stopped on an unchanged10s listing wait before authentication/staging.
Do not replay its consumed driver. Future admission must consider every
filesystem read operation and current storage; extending one timeout alone
does not qualify a reliable transport.
[Preserved late-reply evidence](verification/storage-reply-delay-live-2026-11-19.json)

The November19 cached C1 experiment stopped during source readback at50,688
of266,240 bytes, before any stage or restart. Never equate a partial package
read with source verification. The failed driver claim remains consumed; its
read handle closed and logout was sent. The historical cleanup path does not
read the final role, so that observation remains explicit rather than assumed.
A separate public128-byte read tests transfer reliability before another
installer is admitted.
[Preserved stop](verification/cached-c1-readback-stop-2026-11-19.json)

Payload names and signature names share the same basename; signature extension
is `.sig`. The qualified owner key is RSA-2048; detached signatures are 256-byte
PKCS#1 v1.5 SHA-256 signatures over the complete payload. Each owner should use
their own key and local bootstrap; never share this mower's DPAPI-protected
private key. The tools also verify the expected public DER digest.

| Package | Payload SHA-256 |
| --- | --- |
| Diagnostic `cxu-bf74fa531cf04c04.bin` | `f24864d5fba18a7a59626483fcef81729b816b7f55b82e56ed7bfc3a30dfbc73` |
| Restore `cxu-dd753bdd36455597.bin` | `c2115bb711ceaa15c0f233671adfff72befa61f4e58f0fbcc4ed43694882fda5` |

Both payloads are 266240 bytes: a 4096-byte code/control region followed by two
complete 128 KiB sector afterimages. The fixed native RAM worker is 812 bytes.
The payload limit enforced by the normal application is **327656 bytes**
(`0x50000 - 24`), not the bootloader's looser 1 MiB header limit. A complete
2 MiB application cannot be uploaded as one such RAM payload.

`4842/1` stages one signed file, argument ASCII filename padded with NUL to
**196 bytes**. Require result 0 and empty response. The native application
verifies the signature and creates an external SPI staged image:

| Offset | uint32 field |
| --- | --- |
| 0 | Format/version 1 |
| 4 | Payload length |
| 8 | Sum of all payload bytes modulo 2^32 |
| 12 | Flags/reserved 0 |
| 16 | Data offset 24 |
| 20 | Sum of the first 20 header bytes |
| 24 | Payload starts |

These additive checksums are native corruption checks; authorization comes from
the separately verified signature. The bootloader header reader at `0x0801CE04`
and loader at `0x0801CE6A` read SPI, copy through `0xC0000000`, verify body sums,
then hand off at `0x0801CF5C` by copying to `0x20000000`, loading the stack pointer
and invoking the reset vector. A staged RAM installer is not itself an ordinary
Main application image. It must not call overwritten bootloader SRAM globals.

After an acknowledged stage, send **one** `4562/0` NormalRestart. No reply is
expected once restart begins. Lost stage acknowledgement or ambiguous restart
is a stop for inspection, not permission to repeat either operation.

## Fixed flash worker and verification

The independent worker checks exact MCU identity, flash size/options/protection,
preimage CRCs, afterimage CRCs and unmodified regions before unlocking flash.
It programs only sector 6 (`0x08040000`, 128 KiB) and sector 23 (`0x081E0000`,
128 KiB). It verifies both complete sectors before clearing its reload flag and
requesting normal-app reset. No mass erase or option-byte write is included.

The native application footer is at `0x081FFF00`: four uint32 values for version,
application length, application byte sum, and byte sum of the preceding 12 footer
bytes. The application begins at `0x08020000`. Preserve the bootloader and update
the footer together with any changed application bytes.

Before staging require fresh exact identity/image, stopped owner-ready physical
setup, battery at least 20%, FOTA state 1, connection 0, automatic/apply flags 0,
and full signed-source readbacks. Keep power stable and retain a matched explicit
recovery plan. Do not stage a new trial over an unreviewed existing installer.

After startup, collect native logs and 12 stable version checks over a minute.
The accepted trials contained a known `SystemSettingsCore AutoConfig(5) ->
Idle(0)` sequence requesting a 3-second power cycle. This is classified by exact
logs, not suppressed. Reject other unexplained/additional restarts. Owner visual
checks and logged Main startup counts are separate evidence.

Verify all 128 expected flash blocks before retiring the owned installer. The
extension uses `5826/1` with arguments `01 01 00 || ASCII("cxu-fw-sha256-") ||
sixLowerHexOffset || NUL`. Offset is relative to `0x08000000`, 16 KiB aligned,
0 through `1fc000`. Successful response is uint32 length 32 followed by SHA-256.
Compare each digest to the corresponding expected bytes, not just another
previous device reply. The request remains serialized with native SHA handling.

After exact target image and reviewed startup, `4842/2` invalidates **only this
owned staged installer**; require result 0/empty. Log out with `4664/15`, then
require `4664/0` level 0. Restore the saved backend endpoint and remove the
temporary firewall rule after transfer, including failed-transfer cleanup.
Detached invalidation was acknowledged; raw SPI header bytes were not independently
read with the probe absent.

## Source map and recovery limits

| Source under `firmware-research/` | Responsibility |
| --- | --- |
| `prepare_wifi_transport.py`, `440iq_private_lan_tls.S` | Initial LAN transport patch |
| `prepare_owner_installer.py`, `owner_update_key.py` | Exact-name owner verification and local key/signing |
| `prepare_wireless_verifier.py`, `wireless_verifier_host.py` | Read-only complete-image fingerprints |
| `wifi_link_probe.py`, `wifi_file_probe.py` | TCP link, RPC framing and file transfer |
| `prepare_verified_workers.py`, `prepare_ram_flash_worker.py` | Matched fixed payload generation |
| `verified_worker_upload.py`, `verified_worker_pin_form.py` | Qualified Wi-Fi upload and independent file checks |
| `verified_wireless_worker.py` | One-shot stage/restart, startup/image verification and retirement |
| `no_keypad_install.py`, `test_no_keypad_install.py` | Separate qualified PIN-free diagnostic/restore; original sealed worker modules/bytes preserved, typed local-login checks and new one-shot claims |
| `startup_no_pico.py`, `startup_config_cycle.py` | Read-only startup observation and cycle classification |
| `verified_worker_recovery_host.py`, `verified_worker_recovery.tcl` | Explicit, matched SWD recovery only |
| `capture_mow_start.py` | Read-only original start-lockup capture |

The host scripts depend on excluded local firmware, model/decompiler inputs,
private keys and sealed evidence. A fresh clone cannot run an installation.
Defaults are offline; execution requires explicit flags, exact evidence and
unused exclusive attempt claims. Keep the claims and failed trial directories.
Do not reuse old `e596/fede` packages or historical restore commands against
`0ec500`; they restore a different baseline.

General arbitrary-image updates, a different sector pair, cold-power-loss or
interrupted-erase recovery, and a stock software-only bootstrap are **unqualified**.
The fixed worker's retained-RAM reload policy does not prove recovery after
battery loss. A failed/ambiguous activation must preserve its state for review;
there is no automatic retry, restore, reset or bootflag override.

The accepted local evidence is under
`firmware-research/private/verified-worker-updates-20261030/`:
`upload-qualification.json`, `connected-write-restore-qualification.json` and
`detached-write-restore-qualification.json`. These records bind source and result
hashes. Raw private evidence and OEM firmware are intentionally not in Git.

The newer guarded Service-connection candidate uses a separate fixed sector
5/23 pair and host adapter; it is prepared but not installed. Its package,
claim, PIN-free admission and exact-restore instructions are documented in
[onboard logging](440IQ_ONBOARD_LOGGING.md#fixed-candidate-installation-adapter).
It does not replace the accepted pair above or provide a stock software-only
bootstrap. The connection experiment still needs Bluetooth setup and must not
be described as continuous authenticated Wi-Fi log upload.

A [separate Paused-aware pair](440IQ_ONBOARD_LOGGING.md#separate-paused-aware-trial)
now has offline native/host/recovery checks, local signatures and a completed
owner-device diagnostic write/exact restore. It permits
native Paused with the driver released, preserving the other gates and the
actual state in every report. This cycle used Bluetooth delivery and activation,
no physical STOP, no operator PIN and no Pico. Full before/after images,
startup, owned-stage retirement and logout passed; the final image is `0ec500…`.
The attempted Service-only Wi-Fi callback stopped at Windows approval before
an endpoint change or update-check request. Continuous logging/upload remains
unqualified. [Live evidence](verification/paused-wifi-live-cycle-2026-11-14.json)
This new pair does not change admission or evidence for the older Stopped-only trial.

A later [live follow-up](verification/wifi-service-live-denial-2026-11-14.json)
fixed the child launcher's process-level PowerShell policy option and verified
an actual temporary rule. The Service connection request then returned5 before
any verified TCP identity exchange. Endpoint/logout/rule cleanup and exact
baseline restoration passed. Wi-Fi Service admission remains unresolved;
an approved Windows prompt or successful firmware write is not that capability.

## What another owner still needs

Storage admission must account for erased blocks as well as logical free bytes.
The November14 diagnostic delivery failed partway through a write despite
passing the old logical-space/4-block check. A public read then found only5
free blocks and enabled automatic GC. Preserve the native write result and
returned length on failure; do not infer success from an accepted request or
resume an uncertain file. Remove only known obsolete test sources after exact
local-archive comparison and verified installer retirement. Maps, profiles,
vendor files, format and GC-setting changes are outside that cleanup.

The later four-byte diagnostic found module600 offset12 invalid while the native
automatic-FOTA getter returned off. An offline correction now uses that getter
instead of substituting a value for an invalid raw read. It retains the other
guards. No corrected connection request has been tested. The diagnostic's full
image and read-only cache results are verified, but its second startup is
unexplained; its installer is still owned/pending and baseline recovery is not
complete. Do not treat a stable version, successful read or unsigned correction
as acceptance of that firmware cycle.
[Current evidence](verification/fota-cache-read-live-2026-11-14.json)

An exact supported firmware/board baseline; their own verified backup and signing
key; an initial physical bootstrap or a separately proven software bootstrap;
matched patch/restore/recovery artifacts; then the same transport, image and
startup gates. Current identity/IP constants and local evidence paths are specific
to this investigation. Porting means rebuilding and qualifying those artifacts,
not removing identity checks. A public installer and solderless fixture are future
work. See [sharing notes](SHARING_AND_REPRODUCIBILITY.md).
