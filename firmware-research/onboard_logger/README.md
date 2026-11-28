# Offline onboard-logger components

This directory contains a portable RAM ring, a persistent-segment scanner,
and the authenticated upload encoder and acknowledgement check. It builds a
standalone ARM test image. An installable logger needs native task, sensor,
file-system and network bindings, provisioning and an installer.

See [status and native findings](../../docs/440IQ_ONBOARD_LOGGING.md) and
[wire/segment bytes](../../docs/440IQ_ONBOARD_LOGGING_PROTOCOL.md).

Build and run host sanitizer checks using an existing Linux ARM GCC toolchain.
This repository's Windows setup already has it in Ubuntu-22.04; no package
installation, repository clone or submodule update is performed:

```powershell
wsl.exe -d Ubuntu-22.04 --exec python3 /mnt/f/repos/RoboMower/firmware-research/onboard_logger/build_checks.py
```

The builder prints a new private output path; it never overwrites older runs.
Use that exact output in the independent ARM check, from the repository root:

```powershell
.\app\server\.venv\Scripts\python.exe firmware-research/onboard_logger/check_arm.py --build firmware-research/private/onboard-logging-20261103/<exact-build-directory>
.\app\server\.venv\Scripts\python.exe firmware-research/onboard_logger/check_upload.py --build firmware-research/private/onboard-logging-20261103/<exact-build-directory>
.\app\server\.venv\Scripts\python.exe -m unittest app.server.test_onboard_protocol app.server.test_onboard_journal app.server.test_onboard_upload -v
```

The ARM checker needs the same optional local Unicorn dependency directory used
by existing firmware tests. It rejects source/build hash mismatches and uses a
fresh Cortex-M4 instance per call, retaining test RAM. It does not run the mower
firmware, scheduler or peripherals. Host fixtures and the target flash blob are
generated only under ignored private storage.

The upload check compares ARM packet bytes and frame IDs against the Python
implementation and accepts a saved fixture through SQLite across a receiver
restart. For the optional real TLS check, supply `--tls-cert` and `--tls-key`
for a temporary self-signed fixture with SAN `IP:127.0.0.1`, both under that
private build directory. This starts a bounded localhost listener and tests
certificate pinning and resend with the same endpoint after restart.

The local SHA-256 source is adapted from [TinyCrypt v0.2.8](https://github.com/intel/tinycrypt/blob/v0.2.8/lib/source/sha256.c).
It retains the original license and compression routine, with local type
definitions, volatile state erasure, and a bounded wrapper for two input ranges.

`inspect_bindings.py --output <new-private-report.json>` reads the pinned private
firmware/model archive. It checks selected unchanged native routines in isolated
synthetic fixtures. It makes no Bluetooth, Wi-Fi or other mower request.

`inspect_wifi_boot.py --output <new-private-report.json>` checks the archived
Main image's radio boot and recovery transitions, UART4 defaults, and UART
close and baud-setup register effects. `check_wifi_rom.py --build <exact-build>`
runs the freestanding two-command ESP32-S3 ROM probe against synthetic replies
on ARM. Run `check_wifi_uart.py --build <exact-build>` with the same Python
environment to execute the UART4 handoff and the archived Main UART reopen.
The check models DMA, GPIO, UART status and interrupt registers. It isolates
the firmware's clock, scheduler-lock and log calls. The task that owns the
physical handoff and the stopped-state device test remain unqualified.

The PC receiver has an explicit configuration and launch command. The companion
reads its saved history for the selected mower. The configured Windows receiver
has been tested over localhost with an ARM-generated packet. Native client and
LAN qualification remain separate. [Receiver setup](../../docs/440IQ_ONBOARD_LOGGING.md#pc-receiver)

`inspect_stock_wifi_request.py` runs the archived Main role setter, FOTA
request and backend client admission in isolated Cortex-M4 fixtures. It checks
the exact private image/model and dispatch bindings, with synthetic RAM/SDRAM
and stubbed parameter, list, logging and state-dispatch boundaries. It does not
contact the mower, change an image or qualify an actual connection:

```powershell
.\firmware-research\tools\ble-venv\Scripts\python.exe -B firmware-research/onboard_logger/inspect_stock_wifi_request.py --output firmware-research/private/<new-directory>/stock-request.json
```

The optional output must be a new file inside excluded private storage. The
[findings and remaining gates](../../docs/440IQ_ONBOARD_LOGGING.md#stock-connection-request-archived-code-investigation)
keep this ABI evidence separate from transport and field qualification.

The separate `../prepare_stock_wifi_service.py` builds an unsigned fixed Main
admission candidate. `../prepare_stock_wifi_service_workers.py` creates its
matched unsigned sector 5/23 worker pair, and
`../stock_wifi_service_recovery.py` prepares/checks mocked recovery fixtures.
They neither sign nor contact a mower. Each prepare command preserves earlier
outputs by refusing to overwrite them. The
[candidate notes](../../docs/440IQ_ONBOARD_LOGGING.md#guarded-service-connection-candidate)
describe its access limits and remaining live gates. From `firmware-research`:

```powershell
.\tools\ble-venv\Scripts\python.exe -B -m unittest test_stock_wifi_service test_stock_wifi_service_workers test_stock_wifi_service_loader -v
```

The staged-loader checks retain the observed final-read/stale-buffer limit;
they do not claim that an entered payload proves a complete source read.

`../stock_wifi_service_connection.py` supplies the Service-only connection
transaction for a future leased live driver. It has no standalone hardware
launcher. Its fake framed-peer checks run with:

```powershell
.\tools\ble-venv\Scripts\python.exe -B -m unittest test_stock_wifi_service_connection -v
```

It requires the exact candidate image, excludes PIN/file/install/motion RPCs,
does not replay uncertain writes and records cancellation separately from
verification. The observer and live installation still require qualification.

`../stock_wifi_version_observer.py` provides the explicit-start, single-peer
version observer. Its coupled localhost fixture uses a fake framed mower;
neither a real mower nor a LAN endpoint is contacted by these tests:

```powershell
.\tools\ble-venv\Scripts\python.exe -B -m unittest test_stock_wifi_service_connection test_stock_wifi_version_observer -v
```

The production constructor rejects loopback and preserves existing evidence.
A live caller must still own the native lease and satisfy the fresh owner,
image and installation gates. The observer exposes no file/update commands.

`../stock_wifi_service_probe.py` is the explicit leased launcher. Its default
does no work; `--prepare` seals a private network plan, and `--execute` requires
current readiness flags plus the exact installed candidate. It cannot install
that candidate. See the [launcher instructions](../../docs/440IQ_ONBOARD_LOGGING.md#explicit-leased-connection-launcher)
before preparing any live run. All launcher checks use fixture clients and
PowerShell processes; no owner-mower result is established:

```powershell
.\tools\ble-venv\Scripts\python.exe -B -m unittest test_stock_wifi_service_probe test_stock_wifi_service_connection test_stock_wifi_version_observer -v
```


## Direct native saved-file upload components (uninstalled)

`http_delivery.c` implements a bounded data-only HTTP state machine over caller-
owned nonblocking I/O. It reuses the native-file HMAC envelope and durable ACK.
`http_raw_sdk.c` guards native raw-link protocol registration, local selection,
copy bounds, queue acceptance and owned close dispatch. It does not open or
reserve a native TCP socket. Its transmit front acquires the native encoder
mutex with zero wait, preserves the stock size/reserve/serialize/release order
and rejects partial reservations as uncertain streams. Physical-driver timing,
buffer lifetime and complete task/queue integration remain unqualified.

Build each separately in a fresh excluded directory using the existing ARM
compiler. From the repository root (PowerShell):

```powershell
$taskCompiler = 'firmware-research/private/native-delivery-20261121/dependencies/arm-gnu-14.3/bin'
& firmware-research/tools/ble-venv/Scripts/python.exe -B firmware-research/onboard_logger/build_http_delivery.py --output firmware-research/private/<new-http-build> --toolchain $taskCompiler
& firmware-research/tools/ble-venv/Scripts/python.exe -B firmware-research/onboard_logger/build_http_raw_sdk.py --output firmware-research/private/<new-raw-build> --toolchain $taskCompiler
$env:RML_HTTP_BUILD = (Resolve-Path 'firmware-research/private/<new-http-build>').Path
$env:RML_RAW_SDK_BUILD = (Resolve-Path 'firmware-research/private/<new-raw-build>').Path
& firmware-research/tools/ble-venv/Scripts/python.exe -B -m unittest discover -s firmware-research -p 'test_http*.py' -v
```

The client fixture executes actual ARM C against synthetic files and includes a
real loopback PC HTTP/SQLite transfer. The SDK fixtures need the pinned private
native images, execute selected native routines and explicitly mock their
transport/list/scheduler boundaries. The public source does not include those
vendor images, dependencies or an installer for these components. Native socket
ownership, scheduling, complete image/recovery qualification and the five field
acceptance criteria remain unrun. See the current logging checkpoint for limits.
