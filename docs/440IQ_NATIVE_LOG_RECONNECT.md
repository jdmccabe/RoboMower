# Native log reconnect correction

Status, December 3: corrected 5AF firmware is installed. All 128 blocks matched,
12 startup-version checks passed, and installer retirement was acknowledged.
The PC receiver delivered an initial authenticated batch of 23 new files and
258 samples. Continuous mowing and outage acceptance remain pending. See the
[live installation evidence](verification/native-log-installed-initial-wifi-2026-12-03.json).

## Observed failure and cause

The installed client completed a real authenticated 64-file batch, then stopped
reconnecting. A read while mowing showed Closing, an outstanding CLOSE, native
socket Idle, and a previous peer-close notification. The saved-file collector
continued running. The mower was reachable on its normal Wi-Fi network.

The old client queues a disconnect when it sees idle without a processed terminal
receipt. It can also queue one after receiving a terminal event but before the
native handler stores idle. The unchanged native request function queues a radio
operation; it does not complete an idle disconnect locally. A redundant command
can therefore wait indefinitely for a reply. This bug is in our client. The
observations do not establish a Husqvarna security vulnerability.

The correction waits for both a native terminal receipt and idle before retiring
the lease. It never sends a new disconnect while idle or while a terminal handler
is finishing. A positive OPEN reply clears a terminal marker that arrived while
that OPEN was pending. The connection is still closed normally when it remains
connected without terminal evidence. No delay substitutes for a reply.

A truly unanswered accepted OPEN or CLOSE remains held for diagnosis. Peer-close
cannot acknowledge a separate outstanding command. This correction does not
claim a general recovery from every radio/driver failure or every possible RTOS
interleaving. The reproduced idle/terminal orderings are its acceptance scope.

## One batched release

- The corrected client, with the existing diagnostic schema and saved-file format.
- PC admission for its exact firmware digest, retaining prior supported images.
- Full identity and 128-block image verification, file HMAC and durable database
  commit before ACK. No general image allowlist or authentication bypass.
- The normal owner installer and bounded public keep-alive while a one-use local
  PIN form waits. An uncertain keeper close prevents installer launch.
- A complete matching baseline restore, with unchanged owner authentication,
  signatures, security preferences, motion interlocks and minimum power/storage.

The earlier PC recording-segment correction is retained. No PIN setting, EPOS
map, mowing pattern, key, encryption or unrelated mower behavior is changed.

## Offline checks

`firmware-research/test_native_log_reconnect.py` executes the compiled client and
unchanged native terminal-handler instructions. It tests both event orders,
long-delayed native state stores, pending commands, queue refusal, late callbacks,
foreign ownership, repeated uploads, file authentication, lost ACKs and a virtual
30-minute stream with separate PC and Wi-Fi outages plus restarts. RTOS scheduling,
radio replies and the filesystem remain explicit fixture boundaries.

The fixed-sector worker/loader tests cover exact final flash bytes, footer-last
programming, reset, changed-sector verification, flash failures and partial-write
recovery. Fifteen separate OpenOCD `noinit` fault cases exercise the recovery
controller without connecting a probe. PC tests cover persistence, import rollback,
duplicates, history, authentication and atomic exact-image plan activation.

The normal owner transaction tests cover the complete upload/verify/stage/restart
and retained restore, falling battery, wrong image, ownership and uncertain
outcomes. Local form tests use fake PINs and processes only. Actual native RSA
and staging checks must also pass for both exact signed packages before release.

## Consolidated hardware run after offline qualification

Do not use an offline pass as field acceptance. First check remote readiness and
identity. Use one ordinary owner login for one installation, verify every target
block and stable startup, and retain the verified restore. Activate the PC plan
only after an independent exact readback. Then test repeated automatic delivery,
30 minutes of real mowing, separate five-minute PC and actual mower Wi-Fi outages,
restart persistence and normal charging. Report missing samples and source timing.
Do not repeat an uncertain firmware command or request another PIN to investigate
an unqualified candidate.

## Additional PC batch for the next run

The [consolidated test instructions](440IQ_NATIVE_LOG_BATCH.md) add saved-run
quality and fault observations, visible delivery diagnostics, and a one-PIN
install/readback/receiver-plan handoff. The qualified firmware and signed pair
remain unchanged. These are offline-qualified additions; actual repeated
radio delivery and the five complete field criteria still need the hardware run.
