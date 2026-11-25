# Sharing and reproducing this research

This repository records our own host tools, patch generators, tests, hardware
observations and protocol findings. Start with the
[Wi-Fi firmware protocol](440IQ_WIFI_FIRMWARE_PROTOCOL.md). It separates measured
capabilities from untested possibilities and identifies the initial-access barrier.

This public repository is a sanitized source snapshot. The private local Git
history is not published. There is no general-purpose installer or selected
redistribution license. See [publication scope](../PUBLICATION.md). Third-party
material keeps its own terms.

## Kept outside Git

Private firmware backups and packages, vendor app/updater/decompiled inputs,
device logs and maps, credentials, DPAPI signing keys, temporary PIN forms,
hardware photos containing device labels, downloaded tools, build environments
and pinned third-party checkouts remain in their existing local folders.
`.gitignore` excludes them; a commit is not a backup of those files.

No PIN, API token or private signing key is needed to read this repository.
Scripts locate sensitive inputs under ignored private directories rather than
embedding credentials. Public filenames, protocol IDs, code addresses and image
hashes are research metadata; they do not supply the missing OEM firmware or keys.
Some historical scripts/docs contain this mower's identifiers and LAN addresses.
Review those before publication; the current scripts intentionally target one mower.

## Reproducibility limits

The experimental update scripts are pinned to actual private baseline bytes and
hash-bound qualification evidence. Their offline gates fail when those inputs
are absent. Do not weaken the gates to make a fresh clone execute. Obtain and
verify your own firmware, model metadata and signing identity, then port and
qualify the changes for that exact version. Stock behavior and alternative
models are not covered by the single-device result.

Source-only framing/host tests can run without a mower. Tests that execute native
ARM instructions or compare exact OEM bytes need the owner's local inputs and
analysis dependencies. Recorded historical passes are not fresh-clone test results.
`docs/verification/` contains compact summaries verified against the retained local
records; it does not contain raw firmware or independently downloadable evidence.

The current research environment is Windows/PowerShell and Python 3.14. BLE uses
`bleak`, signing uses `cryptography`, disassembly uses `capstone`, code generation
uses `keystone-engine`, and native instruction tests use `unicorn`. OpenOCD and
the official Pico debugprobe were used for initial SWD access. Versions and
upstream references for the earlier OpenMower conversion are recorded separately
in [SOURCE_AND_BUILD_RECORD.md](SOURCE_AND_BUILD_RECORD.md).

For other owners, the highest-value next portability work is a qualified temporary
SWD contact fixture and a per-owner bootstrap/package preparation flow. A new
stock software-only route remains a research question. Routine fixed wireless
write/restore is already proven after bootstrap; it does not fix the original
post-charge start refusal or replace the mower's complete software stack.
