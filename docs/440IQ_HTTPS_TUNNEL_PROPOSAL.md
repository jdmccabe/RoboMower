# Proposed HTTPS tunnel test

Status: owner approved the Cloudflare test, and it completed. No HTTP request
reached the collector. The original endpoint was restored and verified; final
login level was zero. The tunnel and PIN form are closed. The previous local
endpoint test's firewall rule was removed; the temporary hotspot was stopped
after the owner confirmed home Wi-Fi restoration.

## Concrete experiment

Use Cloudflare's free Quick Tunnel to supply a temporary `trycloudflare.com`
hostname and publicly trusted HTTPS certificate. No owned domain is required.

Path: mower -> Cloudflare HTTPS endpoint -> encrypted outbound tunnel ->
dedicated loopback collector on this PC. The collector is separate from the
PIN form. It exposes no workspace files and offers no firmware. It will save
only a bounded diagnostic request privately and return HTTP 503.

The helper will save and verify the original FOTA endpoint, direct one
PIN-authorized check to the tunnel, then restore `fota.husqvarna.net:443` and
verify logout. Both automatic-install flags must remain off. Close the tunnel
after the bounded test. No factory reset, map write or firmware installation.

## Information crossing the third party

Cloudflare terminates HTTPS and can process the decrypted update request. That
request may contain the mower serial number, board inventory and device
authentication material. Its exact content is not yet known. The PIN form and
PIN remain local and separate; this tool does not send the PIN through the
tunnel. Existing authorization to send inventory to Husqvarna did not authorize
this new recipient, so owner approval is required before the test starts.

## Interpretation limits

A received mower request would establish a path to inspect the update
protocol. It would not supply firmware by itself. The mower could still reject
the certificate because of its trust roots, hostname policy or pinning.
Quick Tunnel proxies HTTP; a proprietary non-HTTP TLS protocol would require
a different approach. No received HTTP request would therefore be inconclusive
without additional evidence.

Alternative: power off and inspect actual circuit boards and service connectors,
which requires opening the sealed chassis. That can identify readback options,
but protected flash may still prevent extraction.

## Preparation evidence

Official cloudflared 2026.9.1 Windows amd64 binary: Authenticode Valid and
SHA-256 matched the GitHub release asset digest:
`2837888cc0f5d58f15b6dc478376de90b4d3ba5241c7947455d1e0a0df429712`.
No service or system installation was used. The process has a 20-minute bound
and a stop marker; the check helper requests shutdown when its test finishes.
Four offline tests passed, including restoration of the tunnel hostname after
a simulated operator-check failure. The collector accepts at most five requests
of at most 64 KiB each after the check is armed. It never serves saved content.

Private evidence: `firmware-research/private/https-tunnel-20260912-night/`.

## Observed outcome

The PC verified the public HTTPS certificate and health-token route. A separate
PC handshake also succeeded with TLS 1.2 / ECDHE-RSA-AES256-GCM-SHA384, a cipher
offered in the mower's earlier ClientHello. Its issuer was Google Trust Services
WR1. This does not establish that the mower trusts that issuer.

The mower accepted one check; six observations between 20:24:31 and 20:25:22
local showed Idle, no offered version and connection status 1. No `request-*`
file was created. Readback confirmed the vendor endpoint was restored, and
logout returned level zero. The helper exited with code zero and stopped the
tunnel. No firmware was obtained or installed.

The initial absence of an HTTP request was inconclusive. Subsequent read-only
Wi-Fi log extraction resolved the failure category. In
`private/wifi-debug19513.gzip`, the exact tunnel hostname appears twice followed
by `esp-tls-mbedtls: mbedtls_ssl_handshake returned -0x2700`. This is
`MBEDTLS_ERR_X509_CERT_VERIFY_FAILED`, according to the
[Mbed TLS source](https://github.com/Mbed-TLS/mbedtls/blob/development/include/mbedtls/x509.h).
The log also explicitly enables certificate validation before connecting.
After rollback, it records a successful socket connection to
`fota.husqvarna.net:443`. Thus certificate verification blocked this tunnel;
it was not merely a missing HTTP request or an unverified restoration.

The log does not include the detailed verification flags, so the particular
chain, hostname, date or trust-policy failure remains unknown. Pinning is still
not established. Log timestamps differ from PC times; correlate the exact
unique hostname and sequence, not assumed clock synchronization. One operator
check caused two internal connection attempts; the helper did not retry the
PIN or issue a second check.

The WifiBle file listing contains logs and Bluetooth configuration, with no
exposed certificate store. Its exact model marks Network.GetCertificateValidation
and SetCertificateValidation as advanced-only; that access is not available.
No trust-store or certificate-validation setting was changed.

Source: [Cloudflare Quick Tunnels](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/do-more-with-tunnels/trycloudflare/).
