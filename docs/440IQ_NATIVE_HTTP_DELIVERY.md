# Native data-only Wi-Fi delivery

## Scope and status

This is an exact-version owner modification for Main112.3 on the investigated
440iQ. Offline integration is qualified; physical radio/RTOS timing and all five
field acceptance criteria are still unrun. Private images, keys, signatures and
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
`native-http-delivery.json` and `native-http-image.bin` have been commissioned.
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
