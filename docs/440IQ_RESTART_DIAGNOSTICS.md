# Main 112.3 reset diagnostics

**PIN-off control, November19:** a fresh normal restart passed without keypad
input: one Main start, its own stable minute and full unchanged baseline.
The native PIN-off preference and current authentication counters persisted.
The first recording stopped on a local PermissionError after nine checks;
logging disable and link cleanup succeeded. Its delayed read-only follow-up
verified PIN-off and the full image, but spans standby/wake and remains an
unaccepted two-start window. The subsequent control has separate claims and
reader-tolerant local JSON commits. Only the local final rename can retry;
no authentication, reset or log-control replay is admitted.
[PIN-off startup evidence](verification/pin-off-startup-live-2026-11-19.json)

**Fresh physical connection, November19:** a new ordinary-reset control passed
with the baseline unchanged. It released the old physical BLE connection,
opened a fresh one, and captured its own minute and saved startup files. The
unchanged classifier found one Main start. All128 fingerprints matched before
and after;289 live messages and three complete gzip files were captured.
Logging was disabled with an acknowledgement. PIN protection and current
authentication counters stayed unchanged; no local PIN or firmware was sent.

The earlier same-connection control remains failed. Its later read-only
follow-up recovered full image/log bytes, but its log window spans a Standby4
transition between two Main starts, so that window remains unaccepted by the
classifier. It is not evidence of two immediate boots in the new control.
Do not reinterpret the older C1/restore startup records using this result.
[Verified fresh-transport startup](verification/physical-reconnect-startup-live-2026-11-19.json)

**November19:** the separate native log-save control passed after storage
cleanup: one new closed2,081-byte gzip read back completely, PIN/current
counters unchanged and128 baseline blocks matching before the save. It has
no restart or current stable-minute observation, so no startup classification
is assigned. The old ordinary/C1 results remain unchanged. The next control
must capture a fresh ordinary restart and compare its own file snapshots.
[Native persistence evidence](verification/native-log-persistence-live-2026-11-19.json)

**Storage rescue, November18:** the root inventory contained68 unique
owner-named package/signature files totaling8,706,048 bytes. Two duplicate
binary-name entries were excluded from the pilot. Eight unique obsolete files
(four packages,943,360 bytes) were copied to a dedicated local backup, verified
against the owner public signing key, and matched to native SHA256 values
before removal. Current qualified recovery packages and November14 experiments
were retained. All eight Remove requests returned native success.

The immediate capacity read timed out; no removal was repeated. A separate
read-only inventory verified all eight paths absent. Used bytes fell from
10,757,019 to9,803,859 and free blocks increased from1 to4. Main remained Stopped,
driver0, error0 with PIN protection enabled. No map/settings path, format,
manual GC, firmware or restart command was involved. Normal log saving is the
next changed-state control; the original save and restart failures stay intact.

[Verified upload cleanup](verification/owner-upload-storage-cleanup-live-2026-11-18.json)

**Storage blocker, November18:** the ordinary control's live trace contains
`FileSystemSpiffs.c/435/^-10001^0^...` while creating a new Debug log, saving
settings and opening a temporary CBOR-export file. Upstream SPIFFS defines
`-10001` as `SPIFFS_ERR_FULL`. Public volume0 info reports14,246,193 total bytes,
10,757,019 used bytes,448 blocks, only1 free block and6,882 deleted pages.
Automatic GC reports enabled. Nominal unused bytes do not establish that these
failed allocations can succeed. The relation to the old startup bug is still
a hypothesis; storage must be understood before further installer writes.

One normal public `LogMultiFile.SaveLog(0)` returned1, but no newly nonempty
closed log appeared after the bounded wait. The response acknowledges queuing,
not persistence. No second save/reset, deletion, GC or format was attempted.
The PIN preference and authentication counters remained unchanged. A read-only
root inventory is the next step; preserve all map/settings files and back up
any proposed cleanup target before changing storage.

[SPIFFS error definition](https://github.com/pellepl/spiffs/blob/master/src/spiffs.h)
and [native storage evidence](verification/native-log-save-storage-full-live-2026-11-18.json).

**Ordinary restart control, November18:** one NormalRestart was sent with the
case closed, Pico detached and no local PIN entry. Direct Service login and
128 baseline fingerprints passed first. Logging reattached after7.96 seconds;
335 messages and12 stable version checks were captured, logging was disabled
with an acknowledgement, and all128 baseline blocks matched afterward. Native
state remained Stopped, driver0, error0, with the same enabled PIN preference.

The control is **partial**: the saved directory contained no newer nonempty
closed log file, so the frozen startup classifier could not run. No firmware
was installed, no restart was replayed, and earlier unexplained startups remain
unaccepted. The next check is the public file-logger configuration and its
buffer/save behavior, rather than another restart.

The first preflight stopped before reset on an unnecessary Home-mode condition.
Saved Auto mode is distinct from runtime Operating state. The revised control
retains typed native Paused/Stopped, driver0, error0, power, battery and FOTA
gates while observing mode and PIN protection without changing them. A later
public attachment timeout sent no authentication or reset; a separate public
identity/state/keep-alive check passed before proceeding. All runs and consumed
authentication/restart claims are retained.

[Ordinary restart evidence](verification/ordinary-restart-control-live-2026-11-18.json)

**Later November18:** the separate fixed Service login/logout passed. It
verified128 baseline blocks, established Service role2 with one matched-key
signature, logged out to public role0, and checked the PIN preference and all
remaining-attempt counts unchanged. No local PIN, firmware, restart, settings
or motion command was used. The25-test host qualification and exact source
seal preceded execution. This establishes the direct management login path,
not Wi-Fi upload or startup recovery.

The next bounded control is an ordinary restart with early native logging,
using this direct authentication path and a fresh one-shot claim. The old
restart driver and all failed startup records remain preserved and blocked
from replay. No ordinary restart was sent in the login diagnostic.

[Verified Service login/logout](verification/service-login-live-2026-11-18.json)

**November18 update:** Bluetooth is reachable after the owner brought the mower
near the PC. All128 baseline blocks matched. One public Service challenge
returned the expected36 bytes/key2 in1.371 seconds, with STOP protection enabled
and without entering a PIN or sending a signature. The strict trial remains
partial: Logout returned native result1, then the owned logical link closed
with an acknowledgement. A fresh public follow-up timed out before identity.
No firmware, restart or motion command was sent. The old extra Main starts and
the earlier authentication timeout remain unexplained.

The archived Logout path removes a login-list entry and returns result1 when
none exists. That is consistent with this unsigned request, but it does not
retroactively acknowledge the failed logout. A complete Service login/logout
will be qualified separately before relying on it for management operations.

The tracer now uses an explicit nonce-only policy. It observes the PIN preference
without changing it, retains the other typed state/power/image checks, and uses
public block status plus positive Service-attempt availability. Unrelated
operator-PIN attempts need not match an old snapshot. The signature, PIN-entry,
PIN-setting, firmware, reset and movement wire requests remain forbidden.
The shared firmware-installation policy was not changed. Seventeen offline
checks passed before the live request.

An initial0% reading was followed by twelve stable87% readings with
`Battery.IsReady=true` and approximately19.8V. The25% minimum was retained;
the test was resumed only after changed battery readiness was observed. This
does not establish the cause of the earlier0% sample.

The exact model gives `InitiateAuthenticationV2` and `ChallengeResponseV2` a
30000ms response window; the vendor parser treats this as a minimum timeout.
The older custom Service client used10 seconds. Today's1.371-second response
does not prove that this discrepancy caused the old failure.

[Live challenge component and remaining limits](verification/native-auth-challenge-live-2026-11-18.json)

**Current status, November15:** exact baseline `0ec500…` matched all128 blocks
before and after clearing our owned restore marker for recovery. The later
baseline restore's startup remains **unaccepted**: it has the same unexplained
extra Main start as the corrected C1 diagnostic. The actual reset cause is
unknown. Earlier successful restore/startup results below remain historical
evidence and do not accept either later failure.

Public logging reads and native log captures passed without PIN, Pico,
firmware changes or restart. A fresh logical Main connection on an established
Bluetooth transport enabled logging in314ms and received five native messages.
A later full baseline check also passed. The challenge-only preflight read24%,
below the owner's25% test minimum; a later owner-requested Park follow-up read
21% natively and found an active software STOP blocking the wheels. See the
[Park follow-up](verification/park-command-live-2026-11-15.json). The first attempt
without the initial radio settling delay timed out before logging; that failed
run is preserved. The corrected test retains that delay only for initial BLE
setup, then attaches the fresh logical Main link without it.

The owner would need to reopen the chassis to reach the debug leads. Keep it
sealed and pursue early native logging over Bluetooth. Direct reset-register
access remains offline-prepared and unrun. Bluetooth messages can reveal the
startup sequence but do not directly read the MCU's retained reset registers.

[Verified baseline cleanup](verification/native-autofota-baseline-cleanup-live-2026-11-15.json),
[live log capture](verification/native-protocol-log-capture-live-2026-11-15.json),
[fast Main attachment](verification/early-protocol-log-attach-live-2026-11-15.json)

## Closed-chassis follow-up

Bluetooth is sufficient for the current public status, complete firmware
fingerprint, closed-log and live-log reads. The direct parser read four closed
native gzip files and verified their saved bytes. No Wi-Fi diagnostic result
is claimed by this pass; continuous logging/upload remains unfinished.

The planned ordinary restart was **not sent**. Its first connection timed out
before any identity, logging or authentication change. A separate direct-parser
read then succeeded. The changed controller used that parser initially, verified
all128 baseline blocks, and received public login/remaining-attempt replies.
Its one Service challenge request timed out; no signature or restart followed.
Logout also timed out. Logical/physical connection cleanup completed without a
reported link-close error, and a later fresh connection reported public role0
and five remaining attempts in each category. That fresh observation does not
retroactively acknowledge the timed-out logout or explain the missing reply.
The failed driver's authentication claim now blocks reuse.

Public power reads found no authentication block, a three-minute keep-alive,
178 seconds remaining, and179 seconds after one acknowledged KeepAlive. This
checks the current temporary keep-alive mechanism; it does not establish the
power state at the instant of the old timeout. The four latest closed files
contained no new sequence above the pre-test watermark, so they do not resolve
that timeout or the earlier extra Main starts.

`trace_auth_challenge.py` prepares a smaller comparison: an established direct
parser, one fresh Service challenge, a30-second response window instead of10,
and packet headers/timing without payloads. It cannot sign, log in, restart,
change firmware, enter a PIN or enable logging. Six focused checks passed.
The restart controller's13 checks also passed after adding its durable
authentication replay guard. These are host checks, not a working restart.

The challenge-only comparison's live preflight read24% and stopped before
fingerprints or any challenge request. Its one-shot challenge claim remains
unused. Resume only after charging above25%, with fresh native readiness and
the same source/test seals. No chassis opening, Pico or PIN entry is required
for that next preflight. The actual cause remains unknown.

[Closed-chassis diagnostics and limits](verification/closed-chassis-bluetooth-diagnostics-2026-11-15.json)

While the owner sends the mower to charge, the challenge tracer has been
improved offline. Host writes now have their own10-second bound; reply windows
remain30 seconds for the challenge and10 seconds for other requests. Progress
records distinguish a partial host write, a completed host write awaiting a
reply, and a matched reply. A completed Windows write is not proof that Main
received or processed the request.

Notification byte/chunk counts, valid-frame counts, pending decoder bytes and
bounded headers for unmatched replies expose more of the failure without saving
payloads. Critical challenge progress is flushed before transmission and after
each completed fragment. The tests cover stalled/partial writes, reply silence,
fragmented replies, wrong transaction IDs, cancellation, redaction and replay
guards. Shared BLE, firmware and installer sources are unchanged. The original
preflight sources and proof remain preserved; the changed tracer has a new seal.

No mower was contacted during this work. The owner's manual Park request is an
action report, not verified charger arrival. The actual authentication result,
extra-start cause and continuous logging/upload remain unresolved.

[Offline trace improvements](verification/auth-challenge-progress-offline-2026-11-15.json)

The November14 cache diagnostic (`7b8ebf…`) also remains historically unaccepted.
Its installer was invalidated only for explicit recovery. The original offline
reset-history investigation contacted no mower; later live work is described below.

## Commands that can mislead an investigation

These are findings from the exact archived Main 112.3 image and model, checked
by executing its instructions with synthetic RAM/registers. All three commands
are Advanced-only in that model. No Advanced login was attempted.

| Native command | Operation | Actual behavior |
| --- | --- | --- |
| `SystemRestart.GetRestartReason` | `4562/2` | Returns 1 if the RAM halfword at `0x20000000` is `0xA5A5`, otherwise 0. It does not read the hardware reset flags. |
| `SystemRestart.GetApplicationStartCount` | `4562/3` | Reads the counter at `0x20000002` and checks its neighboring complement. An invalid pair returns 0. This is a software counter, not a reset cause. |
| `SystemRestart.LogMCUResetFlagsStatus` | `4562/5` | Logs saved nonzero bytes, then **clears all twenty reset-history words**. It is not a read-only query. |

The reset logger is at `0x080427E4`; its clearing instruction is at
`0x0804285E`. Each nonzero byte generates `SystemRestart.c` line133,139,145 or151,
depending on its position in a word. The ordinal counts nonzero entries. An
empty second query would not prove that no resets occurred.

## Where the saved bytes come from

The archived bootloader routine at `0x08003066` reads RCC_CSR at `0x40023874`
and puts `((RCC_CSR >> 24) | 1)` into the first empty byte of the bank at
`0x40002850..0x4000289F`. It preserves previous entries and does not overwrite
a full bank. This routine enables backup writes but does not clear RCC_CSR.
Other reset-flag clearing paths and the complete boot call graph were not
audited here.

ST's [STM32F469 device header](https://github.com/STMicroelectronics/cmsis-device-f4/blob/master/Include/stm32f469xx.h)
defines twenty RTC backup registers and the RCC_CSR reset bits. In each saved
byte, bit0 is the firmware's occupancy marker. Bits1–7 correspond to brownout,
pin reset, power-on reset, software reset, independent watchdog, window
watchdog and low-power reset flags. Several flags can coexist; do not infer
one exclusive cause from a byte. The full reference manual fetch exceeded the
browser's size limit; the register definitions were checked against ST's header.

## What the failed run establishes

The six original gzip files and their manifest hashes were rechecked offline.
They contain twelve stable version observations and two Main startup markers.
They contain no reset-history logger entries. The frozen startup classifier
still reports `Missing ordered config_cycle_request`.

**The actual reset cause and the current contents of the backup bank remain
unknown.** Missing final log lines could have several causes. A normal screen,
a complete flash match, or a plausible configuration-cycle hypothesis cannot
accept that startup or justify replaying its stage/restart command.

Preserve the failed run. The owner has now reported a responsive screen with
no new error, with the mower powered on and stopped. Do not
call `4562/5`, force Advanced authentication, reset the mower, retire the
pending installer as accepted, or weaken the startup classifier to obtain a pass.
Any later recovery needs its own reviewed preconditions and fresh claim.

## Explicit baseline recovery

The owner requested baseline recovery after the screen check. A fresh public
Bluetooth read reported51% charge, Stopped, error0, driver0, active power, idle
FOTA, disconnected FOTA transport, PIN-after-STOP off and no safety-PIN trust.
That older public reader recorded no image blocks because it requires the local
menu to be logged out. It is readiness evidence only.

`fota_flag_baseline_recovery.py` adds a separate, fixed recovery transaction.
It retains the failed result and its unexplained classification. Its first
phase checks every current-image block and both signed restore source files,
then makes one owned-installer invalidation request. It verifies public logout
and every current-image block again. An uncertain reply or any changed block
prevents the second phase. This invalidation is recorded as recovery, never as
acceptance of the diagnostic startup. Raw SPI header bytes remain unmeasured.

Only that complete receipt can admit the separate exact baseline restore. The
qualified worker's image/signature/identity/state/power checks, startup observer,
complete postimage verification and owned-stage retirement still execute. Each
phase has a new one-shot claim. The old diagnostic and restore claims are not
replayed. The wire guard forbids stage/restart during invalidation; the recovery
path cannot install another diagnostic. The minimum remains25%.

Ten focused host tests passed. The source, failed witnesses, signed package and
test result are sealed before execution. This qualifies host admission only;
the live recovery result must be recorded separately.

The first invalidation passed both complete image checks, signed-source
readback and logout. The following restore stopped during a source-file read
with no stage/restart sent. Its finally block closed the read handle and logged
out. The original1800-byte request stream and timeout are preserved; the precise
cause was not captured. A separate admission now uses serialized512-byte reads,
20ms pacing, keep-alive and numeric per-chunk progress. Every byte, EOF and close
still must match. Seven offline checks cover lost replies/close, bad data and
the fresh claim. No uncertain read handle or activation command is replayed.

The changed attempt stopped in standby before authentication or files. It had
first read48% charge, then received an inadmissible zero battery-cache reading
with power mode4. A fresh Bluetooth discovery/read did not restore usable Main
access. After the owner woke it and entered the PIN locally, a separately
reviewed preflight-only continuation used fresh claims and the unchanged reader.

That restore passed both complete128-block image checks. The postimage is the
exact `0ec500…` baseline. Its two logged Main starts include all ordered native
configuration/power-cycle requests and shutdown preparation required by the
already-qualified review. Twelve stable version observations, owned restore
installer invalidation and public logout passed. No PIN was requested by the
restore itself; the manual wake before it did require the owner's PIN. The
earlier timeouts/standby stop and unaccepted diagnostic remain preserved.

[Live recovery and limits](verification/fota-baseline-recovery-live-2026-11-14.json)

[Recovery admission](verification/fota-baseline-recovery-admission-2026-11-14.json)

## Corrected C1 diagnostic: startup remains unexplained

The later corrected-getter diagnostic (`c1a76b…`) was activated once. Its full
image matched independently, but the initial two Main starts again lacked the
ordered configuration-cycle request. It remains unaccepted. A later read of
sixteen logs found the five original gzip files byte-for-byte unchanged; that
rules out those files later completing their missing startup tail. Subsequent
logged standby/wake starts explain only the additional Main starts.

The public `WakeupReasonProvider.GetWakeupReason` (`6474/0`) returned node40,
module0, data0 and raw timing5044. It did not clear flags and is not an RCC reset
cause getter. Its result does not resolve the extra start. No provider reset,
reset-history logger or Advanced authentication request was sent.

A separate connection-only probe stopped before endpoint redirection and the
Wi-Fi request; public logout passed. Its exact timed-out authentication/host-read
RPC was not recorded. `native_autofota_recovery.py` now prepares the same bounded
owned-invalidation/exact-restore method for this specific C1 failure. It neither
accepts the diagnostic nor replays its activation. Sixteen offline admission and
credential-free progress checks passed; live recovery is recorded separately.

[C1 startup stop](verification/native-autofota-startup-stop-2026-11-14.json),
[connection stop and recovery preparation](verification/native-autofota-connection-stop-2026-11-15.json)

The C1 recovery's exact baseline restore also produced the unexplained two-start
pattern. Its first start's saved log ends before the ordered configuration-cycle
request. Twelve stable versions and an independent complete128-block baseline
match passed. This is evidence against treating the new Wi-Fi guard as the
established cause; it does not identify the cause or accept startup.

The C1 installer was invalidated for recovery, but the later baseline restore's
owned marker remains pending. A separate fixed cleanup is sealed after six
offline checks and awaits a responsive-display report. It can invalidate that
marker and verify the unchanged baseline/logout without stage, restart or other
writes. The original failed restore record remains immutable.

The native metadata also exposes public logging controls and diagnostics.
`Log.GetDbgInfo` (`4550/3`) returns ten counters through the native copy routine
at`0x08055B42`; `Log.GetRoboticsProtocolLogLevel` (`4550/2`) reads the current
level. Neither has been called in this investigation. The logging-enable body
at`0x08055AC6` changes routing/queue state, so public access must not be described
as read-only or used without a separate bounded capture/cleanup review. It is
an avenue for collecting startup messages, not a known reset explanation.

[Latest baseline image and pending cleanup](verification/native-autofota-baseline-recovery-2026-11-15.json)

After the owner reported a responsive PIN prompt without entering it, the owned
restore-marker cleanup passed. It verified128 baseline blocks before and after,
one clear acknowledgement and public logout. No firmware, stage, restart, PIN,
settings, endpoint or motion command was sent. Current native state was Active,
Stopped, error0 and driver0 at31%. This removes the pending marker for recovery;
it does not change either failed startup classification or identify a reset
cause. Further investigation can use the normal baseline without replaying the
failed installer.

[Verified marker cleanup](verification/native-autofota-baseline-cleanup-live-2026-11-15.json)

The fixed public logging read then passed without PIN or Pico. It verified the
complete baseline and read level0 plus ten protocol-logger counters:723 records
ignored as module-not-enabled, zero successful/sent records and an empty buffer.
These counters do not prove that the earlier saved startup files were complete.
No logging enable, level change, counter clear, authentication or restart was sent.

Five offline checks execute the archived getter and real copy routine against
synthetic external RAM, cover level values, reject control commands/repeated
getters and malformed replies, and check the offline default. The native literal
addresses are`0xC06B3B8C` for counters and`0xC06AEB6C` for level. The fixture stops
at its synthetic return address rather than executing erased flash there; an
initial fixture error was not a mower fault. Raw counters and failed test output
remain local. The next avenue is a separately bounded native log stream, whose
enable/disable changes RAM routing and queue state and needs its own review.

[Native logging diagnostics and limits](verification/native-log-diagnostics-live-2026-11-15.json)

## Bounded live protocol logs

`capture_protocol_logging.py` now captured three real Main log events over
Bluetooth on the exact baseline. It verified128 baseline blocks, enabled native
logging for five seconds, decoded events from the expected Main channel, then
received the disable acknowledgement and verified public identity/state again.
The234 captured bytes include the expected Main version. Main remained Stopped,
error0 and driver0 at31%; no PIN, authentication, firmware or restart was used.

The event layout matches the archived Main metadata and vendor
`LinkManagerEncoder.DecodeRoboticsProtocol2Event`: type2, family4550, event0,
uint16 length, terminated ASCII. Raw frames/messages remain private. Eight
offline checks cover native routing instructions with synthetic queue/link/print
helpers, event validation, bounded storage, forbidden commands, lost replies and
cancellation cleanup. The actual positive channel ID selects the external
branch of the archived native link classifier. Enable assigns that external
debug route to this PC; disable removes it. The previous external route was not
read or restored. Internal-route preservation was checked in the native fixture.
Neither persistent level changes nor counter-clear RPCs were sent.

This qualifies a short stationary live-log capture. It does **not** qualify
startup/mowing capture, explain the old missing messages, or provide continuous
onboard logging or Wi-Fi upload.

An offline comparison with the original verified `5f65b6…` backup found the
logging dispatch, access-table, handler and native logging-body windows unchanged.
The logging API therefore predates our firmware changes. This may provide a
path to diagnostics on stock mowers without soldering. The current tool still
requires this owner's exact baseline; stock-device admission has not been tested.

[Live protocol capture](verification/native-protocol-log-capture-live-2026-11-15.json)

## Prepared direct reset-evidence read

The existing MEM-AP configuration can read target memory without creating a
Cortex-M target, halting it, configuring flash or invoking a reset. The new fixed
`440iq_read_reset_evidence.tcl` reads device/CPU identity, RCC_CSR and all twenty
backup registers twice. Changed bank data or reset flags stop the snapshot.
It performs no target-memory write or reset-flag clear. Normal debug-port setup
still changes volatile debug-link configuration; this is not a claim that all
debug state remains unchanged.

Six mocked cases passed in the archived OpenOCD/Jim runtime with no adapter or
target initialized. The real `mower.mem read_memory` command was also checked
through command help with `noinit`. No Pico interface or mower memory was opened.
The known Pico was absent from Windows USB inventory. The owner subsequently
confirmed that reaching the leads requires reopening the chassis. This direct
read is deferred; keep the chassis sealed and use Bluetooth diagnostics first.
No probe connection or target-memory read has been performed.

The production Service and Advanced descriptors point to different public RSA
moduli. No Advanced authentication attempt or consuming reset logger was used.
Even a future register snapshot may contain sticky/composite flags, a full or
empty bank, or data lost with backup power. It cannot automatically attribute
an old event to one cause. Both failed startup records remain unaccepted.

[Offline reset-read preparation](verification/reset-register-read-preparation-2026-11-15.json)

Run its offline mock from the repository root:

```powershell
& firmware-research\tools\official-debugprobe-20261022\xpack-openocd-0.12.0-7\bin\openocd.exe -c noinit -c 'gdb port disabled' -c 'tcl port disabled' -c 'telnet port disabled' -f firmware-research/test_440iq_read_reset_evidence.tcl
```

## Reproduce the offline checks

From the repository root, with the private archived image, model and saved run:

```powershell
& firmware-research\tools\ble-venv\Scripts\python.exe -m unittest discover -s firmware-research -p test_restart_history.py -v
& firmware-research\tools\ble-venv\Scripts\python.exe firmware-research\inspect_restart_history.py --output firmware-research\private\restart-history-review.json
```

The output path must be new. The inspector has no network, authentication,
image-writing or live execution entry point. Nine focused tests passed. They
cover clearing, repeated reads, first-empty append positions, a full bank,
software markers/counters, privilege metadata and the preserved failed logs.
An initial fixture failure exposed an incorrect literal-pool address for the
counter; it was corrected to the actual `0x08042960` literal, and the failed
test log was retained. These are offline native semantics, not mower acceptance.

[Recorded evidence](verification/restart-history-offline-2026-11-14.json)
