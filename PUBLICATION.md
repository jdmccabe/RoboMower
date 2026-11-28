# Public source snapshot

Published from the local research checkout on November 25, 2026.

Included: original companion-app source, cloud toolkit, original research tools,
tests, protocol notes and compact verification summaries. Firmware images,
downloaded vendor applications, decompiled vendor inputs, signing keys,
credentials, mower maps/logs, hardware photos, local runtimes and the private
Git history are excluded. The only binary assets are the two app icons.

Device serial, Bluetooth/Wi-Fi addresses, account-specific mower/device IDs,
temporary hotspot details and local usernames were replaced with examples.
The obsolete vendor authentication-key loader is disabled. No local mower
firmware, recovery source or private evidence was changed by this export.

Historical verification records describe tests on the private original bytes.
They do not qualify this redacted snapshot for installation or prove another
mower will work. Several firmware/ARM tests require undistributed inputs.
Fresh-clone cloud/app checks are recorded separately below.

Future publication must repeat the tracked-file/privacy review and update this
sanitized repository. Do not push the private checkout's historical branches.

## Snapshot verification

The production frontend build passed using the installed local dependencies.
All staged files passed a byte-level privacy/artifact audit; Python source and
JSON data parsed successfully (the TypeScript build checked its JSONC configs).
All 39 selected backend tests passed: cloud commands, credential storage,
companion service and security reports. They used fake clients and temporary
data. No new hardware qualification is claimed for this redacted source snapshot.

## November 28 source refresh

Added the read-only socket-inventory source and documented its live observation,
EPOS channel ownership finding, and verified exact baseline recovery after the
workspace migration. The five full logging and delivery criteria remain unpassed.
Private logs, firmware images, owner keys and original history remain excluded.
No app source changed in this refresh; earlier app validation is historical.

## November 28 direct-upload components

Added the uninstalled ARM HTTP file-delivery client and guarded native RAW SDK
primitives, plus the PC native HTTP maintenance-cadence timeout fix. Existing
file/ACK authentication remains in place; no encryption was added. Synthetic
outage/restart and loopback results do not establish mower field acceptance.
Exclusive native socket ownership, RTOS scheduling and an install/recovery pair
are still required. See the current onboard logging checkpoint and evidence.

Fresh sanitized source:11 receiver/history API checks passed using existing
local app dependencies and temporary loopback data. ARM/native checks require
undistributed private inputs and were not rerun in this public checkout.

Follow-up:the compiled RAW data send front now uses a zero-wait encoder mutex
and fails uncertain partial reservations. Twelve isolated wrapper/reference
cases pass; physical-driver timing and exclusive TCP ownership remain unrun.
