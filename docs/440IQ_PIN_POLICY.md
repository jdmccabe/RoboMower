# Optional local PIN policy

Custom PIN firmware remains an **offline prototype**, first prepared October 30,
2026. The owner saved the native Require PIN setting as off on November 1; its
readback is verified. The installed image remains the accepted owner-enabled
`0ec500` baseline. Private firmware is required for the native prototype tests.

See [update access without keypad visits](440IQ_UNATTENDED_UPDATE_ACCESS.md) for
the separate, live-verified Bluetooth delivery and complete fixed installation/
exact-restore route without PIN entry or the Pico. Service-level installation
does not require this custom local-PIN prototype. Normal-use and forced PIN
prompts remain a separate question.

## Live settings check, November 1, 2026

The fully reassembled mower, with the Pico disconnected, passed the read-only
Bluetooth check. All twelve getters returned success and the exact mower/Main
112.3 identity matched. No PIN, login, setting write, keep-awake, reset, firmware
or motion command was sent.

| Setting/status | Observed value |
| --- | --- |
| Require PIN after STOP | On |
| STOP alarm | Off |
| Motion alarm | Off |
| GeoFence | On |
| Local operator logged in | Yes |
| Authentication blocked | No |
| Startup setup sequence required | No |
| Mower state / active error | Stopped (2) / none (0) |
| Battery | 55% |

The first app change reverted to on. After the owner explicitly saved it again,
the live readback returned off, with all other queried settings unchanged.
GeoFence remains on; its alarm recovery can request a PIN, so this preference
change does not establish a completely PIN-free mode.
No custom PIN firmware has been installed. This snapshot reads firmware identity,
not a new full-image fingerprint verification.

Private record:
`firmware-research/private/pin-policy-20261030/settings-20261102T020720189180Z/result.json`.
The directory name is UTC; the check occurred November 1 in America/Chicago.
The compact, owner-identifier-free summary is
[`verification/pin-settings-2026-11-01.json`](verification/pin-settings-2026-11-01.json).
The saved-off readback is
`firmware-research/private/pin-policy-20261030/settings-20261102T021937435028Z/result.json`.

## Intended behavior and toggle

The owner wants normal use without repeatedly entering the PIN. Other owners
should retain protection by default. The proposed capability uses the existing
**Settings > Security > Theft protection > Require PIN code** preference as its
runtime toggle. The Security menu is accessed through a Bluetooth-connected app.
The [440 iQ operator manual, section 5.7](https://www-static-nw.husqvarna.com/hbd/tdrdownload/v2/pub000104398/doc000255931/OM/vZlpIoyHDh8cAB4Ythlx7ECH3HI?httproute=True)
documents that setting and says it governs restarting after STOP.

The generator defaults to the exact original accepted baseline, with no optional
PIN code installed. Explicit `--enable-local-toggle` prepares the experimental
capability. Even with that capability, the native preference must be explicitly
off before automatic local login is allowed. Unknown/noncanonical settings,
failed reads or an unrecognized capability marker retain the PIN requirement.

Turning the preference back on restores the original admission rule for subsequent
logins. It does not forcibly log out someone who is already authenticated. Verify
the next normal logout/startup before calling the enabled protection accepted.
No PIN value is replaced, embedded in a binary or saved by this prototype.

## Why the native setting alone may not cover startup

The model describes `TheftProtection.GetStopProtectionEnabled` (`4736/1`) and
`SetStopProtectionEnabled` (`4736/2`, one bool). The getter is public; the setter
requires operator or advanced authentication. Its actual getter at `0x080DCDAA`
copies the persistent preference at `0x200457A0` to an output byte.

`Authentication.IsLocalOperatorLoggedIn` (`4664/12`, native `0x080315FE`) scans
existing local operator link records. It does not automatically create a local
login when stop protection is off. The native HMI branch at `0x0815F9B2` can
therefore still choose state 5, Entering PIN, after local logins are lost.

The first regression ran that original branch with stop protection off and no
local login. It selected the PIN screen. The desired menu-selection assertion
failed before the implementation. This is an instruction-level reproduction of
one admission path, not a complete physical cold-start test.

## Prototype implementation

Source: `firmware-research/prepare_pin_policy.py`.
Tests: `firmware-research/test_pin_policy.py`.

- An entry hook on the local-operator getter first runs its original code. Only
  three inspected HMI call sites may request automatic local login. Ordinary
  Bluetooth status requests, theft module callbacks and unknown callers cannot
  create a local login through this hook.
- With the opt-in capability and native preference off, the helper invokes the
  native PIN-entry/login routine for the **internal HMI link** `0xA0000000`.
- A second hook at native verifier `0x08032448` recognizes only that HMI link,
  its exact native PIN-entry caller, and a private sentinel outside the keyboard's
  four-digit PIN domain. It checks the preference again. If policy changed back
  to required, it rejects the sentinel without trying it as a guessed PIN.
- Real PIN entries, nonlocal links and other callers return to the original
  verifier with their arguments preserved. Service/advanced command permissions,
  challenge-response authentication, operator PIN, counters and public keys are
  not globally disabled.
- The native successful local-login path creates the actual operator record and
  updates its normal confirmation and safety-PIN state. This is not just a UI
  change that hides a prompt while leaving the mower unauthenticated. The actual
  stop/lift/tilt/blade/wheel interlock code is outside the patch. Physical behavior
  with those interlocks has not been tested for this candidate.

Candidate SHA-256:
`f97a09aa6ba63d5b3991740610d348ed79b7580f6f2ce7ab04c8bfc756099d68`.
It changes 221 bytes in sectors **5 and 23**, including checksums. Hook code is
in previously erased space at `0x081EF000`; a capability marker is at
`0x081EF3FC`. The existing LAN, owner-signature and fingerprint extensions,
bootloader and all other application bytes remain unchanged.

## Verification and limits

Seventeen offline tests pass. They execute the original HMI selection branch,
local-authentication path and link-slot changes in ARM emulation, with platform
mutex/storage/map/logging services supplied by fixtures. The safety-PIN setter is
observed at its native boundary; original PIN cryptography is delegated to, not
requalified. Tests cover protection enabled, three HMI callers, nonlocal/unknown
callers, existing logins, blocked state, setting errors, marker corruption,
sentinel rejection, argument/stack preservation, exact baseline and byte bounds.
The original failing regression and final proof remain in
`firmware-research/private/pin-policy-20261030/`.

This does **not** establish that no PIN will ever be requested. Native forced
PIN reasons, first-use/startup setup, blocked state, GeoFence/alarm recovery,
security-menu flows and a new phone pairing need separate review and physical
checks. The prototype retains the existing forced-PIN branch. The
[vendor connection guidance](https://us-support.husqvarna.com/en/automower/KA-01301)
also distinguishes disabled operational PIN prompts from connection authentication.
Existing paired-app operation must be tested; bypassing all command authorization
would be a different and much broader change.

The already accepted wireless worker writes sectors **6/23**. It cannot install
this **5/23** candidate. No matched signed 5/23 worker or recovery controller is
qualified, and no PIN-policy package has been signed, uploaded, staged or run.
Do not feed this image to the old fixed worker or delete its used attempt claims.

## Next checks

Finish physical reassembly before a Bluetooth inspection. The offline-default
`inspect_pin_policy.py` validates twelve public getters against the exact model;
with explicit `--execute` it records the current preference, alarm/GeoFence,
local-login, blocked, startup, identity and stopped/error state. It sends no PIN,
setting write, keep-awake, restart or motion command. Denied data is unknown.
The helper passed model validation and the live twelve-getter read above.

Read and preserve the current settings first. Then assess how far disabling the
native preference alone meets normal wake/start use, and trace remaining forced
prompts before broadening the prototype. If a firmware test is needed, qualify a
new matched 5/23 worker/restore/recovery set and obtain fresh physical readiness
before any stage. Cold start, sleep/wake, STOP/start, app start, alarms, settings
and re-enabling protection need owner-observed tests. The original charge/start
lockup remains a separate unresolved defect.
