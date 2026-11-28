# GitHub publication

Public repository: https://github.com/example-user/RoboMower

Published November 25, 2026. Verified public `main` commit:
`518eeefbf4845671a9bd262af1587faebbe1e928`.
The remote contains1,233 files and two clean publication commits. Its complete
blob-path list and branch commit matched the locally audited snapshot.

## Separation from the live research checkout

The original working repository has no public push remote. Its history contains
device-specific research and must not be pushed wholesale. The separate public
Git checkout is under ignored
`firmware-research/private/publication-20261125/repo-02`.
Its `origin` points to GitHub. The preparation script and detailed audit records
remain beside that checkout, outside the published tree.

Only tracked source files were exported. Credentials, signing keys, firmware
images/packages, downloaded/decompiled vendor inputs, hardware photos, mower
maps/logs, runtime data, dependencies and original Git history were excluded.
Device identifiers, account-specific mower/device IDs, LAN endpoints, temporary
hotspot details and local usernames were replaced with examples. The obsolete
shared vendor-key loader is disabled in the public copy. No live recovery source
or private artifact was changed by publication.

## Verification and limits

All staged bytes passed the identifier/credential/artifact audit; only two app
icons are binary assets, and they contain no text/EXIF metadata. Python source
and JSON data parsed; the TypeScript production build validated its JSONC files
and completed. All39 selected backend tests passed with fake clients and
temporary data, using existing local dependencies. This is not a fresh dependency
installation or new hardware qualification. Historical firmware evidence applies
to the private original bytes, not to redacted placeholders or another mower.
No redistribution license has been selected.

## Future updates

Repeat the export/privacy review, verify exact staged bytes, and commit/push in
the separate public checkout. Preserve its clean public history. Never add a
public push remote to the original checkout or copy raw private evidence into
the public one. Do not overwrite the pinned live recovery files with their
redacted public versions. Source modifications need their own appropriate
verification; this publication audit does not qualify a later candidate.
