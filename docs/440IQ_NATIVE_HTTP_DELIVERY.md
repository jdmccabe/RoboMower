# Native data-only Wi-Fi delivery

## Scope and status

This is an exact-version owner modification for Main112.3 on the investigated
440iQ. The first installation passed full image/startup checks but did not reach the
HTTP tick because our hook used a blob base instead of its entrypoint. The
corrected real-caller integration is installed and full-image/startup verified.
A fresh ordinary restart exposed native framing rather than HTTP. Physical
radio/RTOS behavior and all five field criteria remain unpassed. Private images, keys, signatures and
raw location logs are not distributed. Initial owner-key bootstrap used SWD;
this work does not establish installation onto an untouched stock mower.

## Onboard lifecycle

`onboard_logger/http_native.c` runs from the existing collector maintenance tick.
It reuses the existing source adapter and immutable READY file packet. Its
private state is allocated from the existing external heap and retained by a
never-started native timer descriptor. It adds no task or writable static data.

Before claiming Internal socket2, it verifies the four installed jump sites,
active power, network readiness, explicit disabled/unsupported automatic FOTA,
idle backend/socket, absent foreign leases, default callback, no requested or
reported TLS, and the expected WifiBle location/raw port. Under the native
scheduler lock it records ownership and acquires one native lease before open.
While owned, backend admission and queued backend dispatch for that role yield
to native demand instead of entering registration. Other roles forward normally.

The state sequence is IDLE, CLAIM, TCP, ROOT, PORT_WAIT, READY, CLOSING. The root
hello and raw-port acknowledgment are separate prerequisites. Link identifiers
are checked against both native tables before creation. Existing protocol slots
and foreign links are preserved. The zero-wait raw send front preserves native
size/reserve/serialize/release ordering. Uncertain partial reservations fail the
stream; they do not replay a fragment. Receive callbacks guard the frame size,
physical source, owner and remaining capacity before the native copy.

A close requests root/socket retirement once. Ownership remains until disconnect
completion and socket state0, with the original timer restored. Timer command
queue refusal defers release rather than blocking. Native foreign endpoint,
callback or client changes are never disconnected or overwritten. Only the
logger's lease is removed. A queued native demand causes a30-second yield delay.

## Upload protocol

The client uses HTTP POST `/upload/native-v1` with Content-Type
`application/vnd.robomower.collector-file-v1` and a fixed Content-Length.
The body is the existing RMCF file envelope from `collector_protocol.py`:
provisioned device identity, mower serial, file number, exact gzip length/hash
and owner HMAC, followed by the saved native CBOR/gzip file. No added encryption
or management operation exists on this endpoint. This is a private-LAN data path.
The complete saved file limit is32KiB. HTTP headers/response and frame work have
fixed bounds; request attempts have a120-second deadline and bounded retry delay.

The PC first checks its configured peer, then HMAC and the exact envelope/file
identity, strict gzip/CBOR schema, quotas and sample consistency. It commits the
archive and decoded samples in SQLite before returning the existing RMCA
acknowledgment. The mower verifies the authenticated acknowledgment against the
current immutable file before advancing its delivery cursor. Lost acknowledgments
can resend exactly the same file; an already committed file yields the same
acknowledgment without duplicate imports. A conflicting file is not accepted.
No request is forwarded to Husqvarna and no vendor registration is emulated.

The native endpoint allows15 seconds of inactivity,120 seconds total and four
workers. Service shutdown interrupts partial uploads without committing them.
Observer errors cannot suppress a durable acknowledgment. Existing certificate
mode and the legacy native RPC receiver keep their own commissioning and limits.

## PC commissioning and status

`app/server/collector_http.py` is disabled unless a separate local
`native-http-delivery-v2.json` and `native-http-image-v2.bin` have been commissioned.
Commissioning pins the local image digest, matching embedded receiver profile,
four socket/task hooks and original-handler trampolines. It reuses
`receiver.dpapi` and `received.sqlite3`; it never generates a replacement key.
The dedicated port must differ from the legacy receiver port. The older
`native-delivery.json` and `native-delivery-image.bin` remain intact.

`collector_delivery.py` starts both independently configured transports. With no
HTTP plan it exposes exactly the legacy receiver status. With an HTTP plan the
app shows HTTP progress and a compact legacy status. The existing collector and
History APIs use the same durable inbox. Counters distinguish new file/sample
commits, duplicate files, active connections and bounded failures. The status
explicitly reports `image_attested=false`: authenticated uploads are not remote
firmware attestation. Full image fingerprints remain a separate Bluetooth gate.

## Installation and recovery

`http_native_package.py` pins one exact baseline/candidate and sectors7/23.
`http_native_release.py` binds current source, exact worker pair, native lifecycle,
real loopback app, owner installer/form checks and the matching15-case recovery
result. It signs using the owner's already-installed RSA identity, adding no
cipher, vendor authentication or new key. The payload size/layout remain fixed.

`http_native_host.py` reuses the paced, one-use normal Operator transaction:
identity/version, all128 current image blocks, stationary/no-driver state,
minimum25% battery, idle updater, preserved configured security prerequisite,
fresh owner PIN, upload plus complete readback of both signed packages, another
full image check, one signed stage and one ordinary PowerCycle. Uncertain login,
write, stage or cycle outcomes are preserved without automatic replay. Firmware
installation requires the already qualified Require PIN off configuration; the
helper never changes it or the default. PINs stay out of URLs, arguments and logs.

The matching new restore covers7/23. The legacy5/23 restore cannot remove the
new sector7 hooks. Before activation, preserve the new complete baseline, sectors,
signed restore, source/qualification receipts and existing owner key privately.
The new OpenOCD recovery controller is only fault-tested with `noinit`; invoking
physical recovery requires a separate reviewed failed-state decision. Successful
writing is not acceptance: require full postboot fingerprints, stable startup,
owner screen checks and then the five real mowing/outage/delivery criteria.

## Entrypoint correction and upgrade preimage

Image generation now pins the native maintenance call at081EA70E to081EA948 and
hooks that entry, rather than the blob base081EA800. The integration fixture
executes the real081EA700 shim on every tick, checking counter arguments and
non-maintenance behavior. Firmware fingerprints alone never proved this caller
reached the HTTP client. The old helper state function is restored byte for byte.

The corrective pair accepts only the exact verified first HTTP image as its
installation preimage. Its target is reconstructed from the known-good baseline,
and its restore returns to that baseline rather than the faulty first image.
The unchanged-flash CRC is identical. Native fixtures prove that the correction
needs only sector23, while restore removes both7/23 modifications. The transfer
reads the entire retained restore plus EOF before any fresh write; partial,
changed or extended files prevent the update. Original qualified recovery
sources remain frozen privately. Separate v2 commissioning files preserve the
old HTTP setup without accepting its wrong hook or silently overwriting it.

## Current physical result and passive diagnosis

The corrected image has passed two separate full postboot fingerprint reads,
12 startup checks and acknowledged retirement of its owned staged installer.
The first postboot timeout remains preserved; no stage or restart was replayed.
That verifies image/startup only. The PC saw connections but no authenticated
HTTP file. Native status showed root hello pending and a held lease waiting for
disconnect completion while socket state was0. Root setup and the real failure/
idle-close contract still need evidence; no third speculative firmware edit is
qualified by the existing component tests.

The PC-only observer reports first-byte shape without consuming the bytes,
storing contents, sending native controls or negotiating TLS. Existing peer,
HMAC, quota and durable-ACK rules remain unchanged. Current-image restart tooling
reuses ordinary owner authentication, exact128-block verification,25% minimum,
stationary/no-driver/idle-updater checks and the redacted paced PIN exchange.
Only one ordinary PowerCycle argument3 is available; its time unit is not
assumed. No package, settings or motion command is available. Uncertain outcomes
are preserved without replay. A fresh one-use PIN form is needed for a new
connection attempt. Original signed-release source trees are frozen privately
before independent PC runtime changes so recovery qualification is preserved.

## November29 native contract review

One fresh ordinary restart reached the PC with native framing but no authenticated
HTTP file. Independent readback matched all128 corrected blocks. The stuck
CLOSING/owned state and idle socket still need their real terminal-callback
contract resolved. The original failed install receipt remains intact.

Unchanged native backend execution selects RootCreateRaw0803A43E with protocol1.
Our C code calls ordinary RootCreate0803A3E8. Real constructor execution confirms
opcode14 versus1A; raw reply1B invokes success CB0009 or failure CB000A, unlike
ordinary CB0005/CB0006. New native-root regressions cover constructors, success,
rejection and unknown-link completion, with list/transport boundaries explicitly
mocked. Combined native-link checks pass17 cases. These results do not establish
private-root routing, radio behavior or peer authentication.

The passive PC observer waits at most250ms for a tiny fragmented control, checks
header and complete-frame CRC where available, and records bounded opcode/type/
size and endpoint-role booleans. It consumes no bytes, retains no packet body,
identifier or name, and sends no native control or vendor registration reply.
The app/upload/history observer suite passes43 offline cases. Existing HMAC,
durable ACK and peer rules are unchanged. Detailed live capture awaits a fresh
ordinary owner restart. Changing only the constructor would be incomplete.

Before another firmware candidate, qualify raw-open callbacks plus failure/idle
disconnect, buffered EOF and ownership release together. Frozen signed recovery
sources remain authoritative; PC-only source changes do not qualify a new
installer. [Evidence and limits](verification/logging-http-native-contract-2026-11-29.json).

## PC-only framed connection reuse (November29)

Observed TCP traffic begins with a valid17-byte unlinked endpoint announcement,
opcode0. It does not establish the sender's Main identity, firmware or authority.
The dedicated listener can dispatch this exact checksummed greeting to the
existing25-second data-only native receiver. Other native prefixes do not enter
that path. The configured peer gate runs first. Support is pinned to the exact
previously verified B934 image, not merely the saved plan's claimed digest.

The reused receiver opens its own Main link, verifies version, serial, public
role and every128 image block before custom file reads. It imports at most one
saved file per connection and returns only the existing HMAC-protected durable
ACK. No PIN, firmware, generic settings or motion operation is available. Vendor
registration requests remain unsupported and never receive authentication
success. Full-loopback refusal, duplicate, PC restart and empty-session cases
are covered. An empty session never advances the log-receipt timestamp.

One real attempt exchanged four frames before failing in link_open, with zero
RPC requests, hashes, files or ACKs. This path is not accepted for field use.
Its dedicated diagnostic subclass records at most16 control metadata entries,
plus the final entry: numeric kind/length/operation/result and channel-role
booleans. It retains no channel identifier, packet body, hash response or key.
The protected original native runtime is unchanged.

While the battery is empty, the private native-framed-paused marker disables
this automatic experiment. HTTP receipt and the normal app remain available.
Remove the hold only after renewed owner readiness, restart the PC service, and
observe the next connection before another firmware change. Original v2 signed
recovery sources remain frozen; PC changes do not qualify a new installer.

Actual unchanged native network tests also distinguish proxy terminal replies
from socket state. Failure posts event3, disconnect posts event4; a changed idle
state then posts event6. An already-idle reply omits event6. Disconnect requests
only queue a proxy operation and never complete locally, including while idle.
The tests do not prove the radio answers an idle disconnect or that its RTOS
queues are drained. Releasing ownership based only on state0 remains unqualified.

[Current result and limits](verification/logging-framed-pc-2026-11-29.json).
