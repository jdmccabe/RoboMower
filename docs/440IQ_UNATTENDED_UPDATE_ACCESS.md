# Update access without visiting the keypad

November 1, 2026. This work separates remote update access from removing the
PIN screen during normal mower use. The optional local-PIN firmware prototype
has not been installed. The owner has now saved the native Require PIN setting
as off; its readback is verified.

**The actual signed firmware package and signature have now been pushed over
Bluetooth without an operator PIN.** Both temporary copies passed complete
readback and were removed. A normal restart and later known-address service
reconnection also passed without local keypad login. Those initial access tests
staged no installer. The subsequent full fixed installation/restore test below
has now passed without PIN entry or the Pico.

## Full installation without PIN or Pico

The assembled mower completed the qualified signed diagnostic installation and
its exact baseline restore without local keypad input or a connected Pico.
All 128 expected 16 KiB flash fingerprints matched before and after **each**
installation, covering the complete 2 MiB image. The final image is the exact
owner-enabled `0ec500` baseline. Each installer was acknowledged, activated once,
verified and retired once, with final logout at level 0.

This used the unchanged qualified sector 6/23 workers and cached signed files
previously delivered over Wi-Fi. Every package/signature byte was freshly read
back before activation. Control and verification used Bluetooth service level 2;
no operator PIN request was sent. Local-operator status and safety-PIN trust were
both 0 before staging and after boot. No new Wi-Fi upload was part of this cycle;
the separate direct Bluetooth signed-package delivery proof remains applicable.

The owner explicitly approved leaving the mower assembled in a safe space with
wheel/blade motion permitted. This is a separate physical setup from the earlier
motor-isolated trials. No motion command or safety-policy change was made.
Pico USB absence was checked; detached signal/ground leads were owner-confirmed.

`no_keypad_install.py` loads isolated instances of the sealed worker/startup
modules. It adds typed stopped/PIN-off/no-local-login checks, an outgoing RPC
allowlist, disabled operator-PIN helper paths, known-address BLE access and new
exclusive diagnostic/restore claims. It preserves original sources, signed
bytes and historical claims. Eight offline admission/one-shot checks passed.
The new claims are now consumed and must not be deleted or replayed.

Both startups passed twelve stable version checks. Both logs showed the already
identified native AutoConfig three-second power cycle; that behavior was
classified, not changed. Owner UI and field mowing acceptance are separate from
these technical checks and were not requested in this cycle. Normal-use/forced
PIN prompts are not claimed removed, and the optional PIN firmware remains
uninstalled.

The owner-identifier-free result is
[`verification/no-keypad-install-2026-11-01.json`](verification/no-keypad-install-2026-11-01.json).
Private qualification and raw evidence are under
`firmware-research/private/verified-worker-updates-20261030/no-keypad-write-restore-20261102/`.
Those directory timestamps are UTC; the local date was November 1.

## Actual signed package delivery

`ble_package_delivery.py` copied the exact qualified diagnostic worker
(266240 bytes, SHA-256
`f24864d5fba18a7a59626483fcef81729b816b7f55b82e56ed7bfc3a30dfbc73`)
and its 256-byte signature
(`c0b730d5b2aceda2feca7653f0b9db571d4a248d301e0c394f04bfb5ee719ff7`).
It used fresh `cxu-<16 lower hex>.bin/.sig` copy names, preserving the previously
accepted cached packages. The host checked the existing signature with the owner
public key; renaming did not change payload or signature bytes.

Both files were present, closed, read back byte for byte and checked for EOF.
Only those newly created copies were then removed and their absence verified.
All 128 flash fingerprints matched `0ec500` before and after the copy. Service
authentication used key 2; no operator PIN was sent or stored. Final logout was
verified. No on-device installer verification/staging was invoked in this step.

This reuses the accepted `ram_worker_upload` file-transfer implementation in an
isolated module with a fixed copy-file provider, through the serialized Bluetooth
bridge. Ten offline bridge/provider cases passed. Changing this provider did not
change the existing package definitions or used installer claims.

Record:
`firmware-research/private/pin-policy-20261030/signed-ble-delivery-20261102T032624490439Z/result.json`.
The nested upload phase's `retained_files` records the files present at upload
completion; its subsequent `own_file_removals` confirms both copies were deleted.

## Bluetooth file delivery without a PIN

The assembled, stopped mower passed a complete **192 KiB** Bluetooth file
roundtrip with TIF login level **0** at the beginning and end. No operator PIN
or TIF-level authentication was sent. The helper created a new random `cxw-*.tmp`
path, wrote every byte, read every byte back, checked EOF, removed the file and
verified its absence. The maximum native write payload was 2018 bytes; the
test used 1800-byte chunks. All 128 internal-flash fingerprints matched the
accepted `0ec500` image before the transfer.

This proves a direct Bluetooth file-delivery route. It avoids the operator-PIN
authentication currently used by the Wi-Fi helper to request a FOTA connection.
It does not require a PIN to be stored on the PC, a PIN-policy firmware patch,
a temporary Wi-Fi endpoint or a firewall rule. It is an alternative transport
for the same TIF filesystem protocol, not a change to installer signing.
The tests use this PC's previously established Bluetooth access. They do not
establish a new pairing procedure or claim that the radio link is unencrypted.

The test file contains inert test data, not a firmware installation. It is not
evidence of a new unattended flash erase/program cycle. The previously accepted
owner-signed fixed 6/23 installer and exact restore remain the programming proof.

Source: `firmware-research/ble_pinless_transfer.py`. It reuses
`wifi_file_probe.round_trip` through one serialized async bridge, including the
existing cleanup rules. Keep-alive requests share the same request sequence;
there is no background reader consuming another request's replies. There are no
stage, restart, settings, endpoint or motion operations in this helper.

Seven offline bridge/admission cases passed before the accepted live trial,
including ambiguous-write non-replay, corrupt-read cleanup, path admission and
native field widths. A retained first trial timed out before file creation;
the next stopped on an incorrect host-side error-field width. The four-byte
native zero-error value initially failed a regression, then passed after the
reader was corrected. Neither stopped trial wrote the temporary file.

Accepted live record:
`firmware-research/private/pin-policy-20261030/pinless-ble-file-20261102T023122663733Z/result.json`.
Its directory timestamp is UTC; the local date is November 1.

## Restart and service access

The next probe is one ordinary native restart of the assembled, stopped mower.
It checks the full image, freshly reads all four existing signed package files,
and authenticates at service level 2 without an operator PIN. It does not stage
or install anything and does not reuse any prior firmware-attempt claim.

`no_keypad_startup.py` requires the exact restored baseline, accepted prior
installer retirement, current battery/FOTA/identity checks, stopped/error-free
state, no driver owner, Main active and Require PIN off. It uses a separate
exclusive claim for one normal restart. Afterward it attempts a stable minute,
reads startup logs, checks all 128 flash blocks again and tests fresh service
authentication. It never submits an operator PIN or asks the owner to do so.

The ordinary restart probe **passed**: all four cached signed files matched,
service level 2 was established without an operator PIN, one native restart was
sent and exactly one new Main startup was found in the logs. Twelve stable
version checks passed over a minute. All 128 post-restart fingerprints again
matched `0ec500`, and a fresh service login and final logout succeeded.

The post-restart state was stopped (2), error 0, Main active (1), Require PIN off,
and **local operator not logged in (0)**. This is the important distinction:
update service access did not depend on a local keypad login. No firmware was
installed and no new installer was staged.

Record:
`firmware-research/private/pin-policy-20261030/no-keypad-startup-20261102T024852618108Z/result.json`.
Its source is `firmware-research/no_keypad_startup.py`. Five offline cases passed. The first
live preflight stopped before sending a restart because the driver-owner type
is uint8, not the assumed uint32. The fixed reader now resolves scalar widths
from the exact Main model. Its actual-width regression failed before the change
and passed afterward. That retained preflight is not a mower failure.

## Reconnection after the quiet period

An eight-second discovery-based check, begun more than four minutes after the
restart probe finished, did not find the mower. That did not establish power-off:
a later 15-second scan found the same address, the known LAN address responded,
and the owner reported the app connected over Bluetooth.

Inspection of the installed Bleak WinRT backend showed that passing a known
`BLEDevice` uses its public address directly; supplying an address string without
a device can require another discovery scan. The new access-only probe and
package-delivery tool use the already identity-verified public device address.
No private backend fields, pairing or security settings were changed.

The known-address access check passed: full 128-block image match, service level
2, authenticated backend-host read, complete cached signature read and logout.
At that time local-operator status and safety-PIN trust were both **0**. No keypad
input or operator PIN was needed. This is live reconnection evidence, not proof
of waking a mower that has been physically switched off. Other app traffic was
not monitored, so independent deep-sleep behavior is not claimed.

Record:
`firmware-research/private/pin-policy-20261030/known-address-access-20261102T031425102285Z/result.json`.
`no_keypad_startup.py --access-only` cannot send the normal restart; its separate
restart claim remains consumed and must never be deleted to repeat the trial.

## Reported Manual action required state

The owner reported that message after the ordinary restart. A read-only
`manual-action` snapshot captured sixteen public values and four closed logs
before any attempt to clear it. A subsequent nineteen-getter snapshot added the
public HMI state/view and safety-PIN trust fields. Native status remained stopped,
with error 0, restriction 0 and driver owner 0. The later HMI state was Intro (1),
view `IViewIntro_ID` (499), local operator 0 and safety-PIN trust 0.

These observations did not block service access or the signed-package copy.
No Start command, error acknowledgement, forced login or PIN change was sent.
No actual failed Start was attempted, so this is not a reproduction of the
original intermittent mowing lockup. Its cause and normal-use PIN prompts remain
separate from the demonstrated update-access path.

The capture now accepts `--known-device` to avoid requiring a new advertisement
and `--ui-status` to include the three additional public getters. Both remain
read-only. Captures are under
`firmware-research/private/restart-analysis-20261024/start-manual-action-20261102T030641353218Z/`
and `start-manual-action-20261102T031100924645Z/`.

## Next firmware priority: fault recovery

November 2 update: the owner reports normal mowing after charging and asks to
defer deliberate reproduction of the intermittent bug until it next occurs.
Automatic/app recovery remains requested. See the
[improvement roadmap](440IQ_FEATURE_ROADMAP.md) for the shared recorder and the
proposed order of behavior changes. The sequence below applies to diagnosing
the intermittent defect when it recurs, not a prerequisite to every new feature.

The owner clarified this priority on November 1, 2026. The fixed diagnostic
installation and exact restore without local keypad PIN entry have now passed,
meeting that prerequisite for the qualified sector 6/23 route.

After that, fix the original intermittent unrecoverable "Manual action required"
state. The owner reports it after charging, stops requiring manual action and
sometimes startup. Menus can remain responsive while Mow does nothing and app
control remains unavailable. Power cycling is an unreliable workaround. The
same message also appears for other, potentially normal reasons; its presence
alone does not identify this bug. The snapshots above did not reproduce a failed
Start and must not be treated as evidence of recovery.

The requested behavior is automatic recovery from most faults, with the other
faults recoverable from Automower Connect without requiring local manual
acknowledgement. Diagnose the underlying states before choosing patches:

1. Capture a failed charge/start or manual-action transition before clearing it,
   including the app response, mower state, fault history and relevant inputs.
2. Identify why a cleared fault leaves Start or app control unavailable. Record
   each fault's cause, clear conditions, automatic retry policy and app action.
3. Verify automatic recovery for the selected faults and app recovery for the
   remaining cleared faults, including a repeat of the original failed sequence.

Recovery must respect active STOP, lift/tilt and blade/wheel safety conditions.
An acknowledgement must not mask an uncleared fault or start motion while an
active safety condition prevents it. This does not assume that the firmware's
current demand for local acknowledgement is necessary. Fault classification,
implementation and field validation remain open; no recovery fix is installed.

## What this does and does not remove

The native Require PIN preference affects local operation after STOP. It does
not grant operator/advanced rights to every Bluetooth session. The Wi-Fi helper's
`5296/8` CheckForUpdate action still requires operator/advanced authentication;
turning the local preference off does not remove that protocol requirement.
Direct Bluetooth file delivery avoids that particular Wi-Fi initiation step.

Installer authorization still uses the owner signing key. The normal-restart
probe uses the separate service challenge-response key already inspected in the
local vendor tools. Those keys are not the operator PIN. No private key or PIN
is committed to Git.

A working service link while the HMI waits for a PIN would establish update
access, not prove that the mower is ready to mow or that every UI prompt is gone.
GeoFence remains enabled. App pairing, security-menu, alarms, cold-start and
other forced PIN paths require separate checks for an entirely PIN-free mode.

The initial access-only checks and the full installation trial above are distinct.
The latter used the owner's explicit approval of the assembled safe-space setup;
the older motor-isolated evidence is preserved. The optional 5/23 PIN candidate
still needs its own matched installer/recovery qualification. Do not install it
with the old 6/23 worker. Arbitrary-image and interrupted-write/cold-power-loss
recovery remain unqualified.

See [the Wi-Fi install protocol](440IQ_WIFI_FIRMWARE_PROTOCOL.md) for signing,
staging, verification and failure rules, and
[optional local PIN policy](440IQ_PIN_POLICY.md) for the separate firmware design.
