# Network-status diagnostic offline review

Subsequent owner direction: keep the native setting off, as explicitly saved by
the owner. The host/release/test files were restored byte for byte from the
qualified release03 source revision, and the entire release seal passed. This
reuses the exact original host qualification, not release04 results for changed
code. The temporary PIN-on host qualification remains preserved as history.
Neither route writes the native PIN preference. Continue the diagnostic on
release03 with the owner's current PIN-off setting and ordinary Operator login.

Fresh release03 preflight `execution/owner-off-preflight-20261123-01/result.json`
passed: correct Main112.3 identity, all128 baseline blocks matched, battery90%,
Stopped2, error0, driver0, Active power, idle updater, PIN preference0 and public
role0. No login, file transfer, staging or restart occurred. The new one-use form
is prepared in `forms/owner-off-install-20261123-01`; installation awaits owner
PIN submission there. No field acceptance credit is claimed.

Active outcome: continuous onboard logging and Wi-Fi delivery into the PC app.
The unresolved condition is the automatic logger connection not reopening after
its first saved-file upload. The next diagnostic reports backend/socket state,
leases and connection prerequisites; it does not repair the lifecycle yet.

The reviewed candidate remains `1b130be7feb9e3dab13b30ea179c58c604810400ababbf67c947477317daeea2`.
Its exact restore remains `1ba82722d7534a691c034c39b50e4f2cc3e44383ccc849b3702bedff79de088c`.
`prepare_logging_network_status.candidate` restricts every changed byte to the
read dispatch pointer, previously erased status annex and image footer. The
status handler delegates other requests to the existing saved-file reader.
Its own code reads fixed state and replies; it does not call security setters,
alter the owner verifier, initiate network connections or write configuration.
This is source/delta evidence, not a physical PIN-persistence result.

The legacy installer required native stop-PIN protection off. For this fixed
diagnostic and its restore, `logging_network_status_host.protected_admit` now
requires it on. The base installer stays unchanged. Repeated transfer, staging,
activation and post-boot retirement checks all use this protected gate. Ordinary
Operator authentication, signature verification, exact image, stationary state,
driver/error, battery, power and idle updater conditions remain required. No
setter or additional RPC permission is introduced. No encryption is added.

The new PC policy requires fresh host/form qualification and a new release seal.
Unchanged native image, worker, signature and recovery evidence may be reused
only after verifying their input hashes. Prior release records are preserved.

Test tooling: Python's Windows socketpair initialization stalled before the
async fixtures could run, including outside the sandbox. The private
`protected-host-checks-03/run.py` uses a queue-only event loop and rejects all
network descriptors/thread wakeups. This runs production request/reply logic
against the fake BLE peer; it does not validate Windows BLE/network I/O.
The existing form tests use actual loopback HTTP independently.

Results: 18 queue-only host/deadline/login tests and 3 actual loopback HTTP form
tests passed. Release04 binds these fresh host proofs to the same native pair;
both existing signatures verified with the installed public key. No signing
key was accessed. The unchanged native candidate was regenerated from the
exact baseline and matched the prepared image byte for byte.

The fresh public Bluetooth preflight reached the correct Main112.3 identity
and read battery90%, Stopped2, error0, driver0, Active power and idle updater.
Native PIN protection was still off. The new policy stopped before image/file
access, login, staging or restart, and closed the link. This is an observed
precondition failure, not a firmware failure. The owner has been asked to save
the native preference on and release the phone's Bluetooth connection.

Next: verify the enabled setting and full current image, then open the one-use
ordinary owner PIN form. After installation capture the native network status
and restore the exact baseline. Verify protection remains enabled after both
installs. The diagnostic is still uninstalled. All five field acceptance
criteria remain unpassed.

Private evidence (under `firmware-research/private/logging-network-status-20261122`):
`protected-host-checks-03/stderr.txt`, `protected-form-checks-01/stderr.txt`,
`installer-qualification-04.json`, `release-04.json`, `release-signatures-04.json`,
and `execution/protected-preflight-20261123-01/result.json`.
