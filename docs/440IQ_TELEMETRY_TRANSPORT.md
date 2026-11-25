# Telemetry without a continuous Bluetooth connection

November 3, 2026. The owner resumed normal mowing and asked whether native sensor
collection always needs Bluetooth. **Bluetooth is the current app reader's
transport, not a fundamental requirement of the sensor data. A standalone Wi-Fi
telemetry route has not been implemented or physically qualified.**

## Existing evidence

| Route | Evidence and limit |
| --- | --- |
| Public cloud API | Supplies status, GPS reports and operating totals. Its inspected schema has no tilt, wheel-rotation or measured-blade-RPM fields. It cannot supply the proposed maps by itself. |
| Fixed native Bluetooth getters | Exact Main 112.3 metadata exposes the required raw measurements. Capture, validation, storage and app readouts are implemented; the first live attempt timed out before identity. |
| Existing LAN/TCP tunnel | A Main version getter and file transfer were physically verified over the native RPC framing. Sensor getter compatibility is plausible, not yet physically verified. |
| Tunnel setup | The accepted route uses Bluetooth authentication, a backend-host change and FOTA.CheckForUpdate. Opening it is not an independently available Wi-Fi service. Current tooling restores the vendor endpoint afterward. |
| Native Network API | The metadata exposes ConnectToHost and socket controls at advanced authorization. Their existence does not qualify a telemetry connection, its callback handling or its effect on normal mowing. |
| Existing onboard logs | Three retained approximately 20 KiB debug logs were inspected. They are diagnostic events, not a qualified continuous position/attitude/blade record. Other logging configurations have not been ruled out. |

The tunnel's exact framing, setup authorization and limits are documented in
[the qualified Wi-Fi protocol](440IQ_WIFI_FIRMWARE_PROTOCOL.md), especially
its setup and handshake sections. Turning off the keypad Require PIN option
does not establish permission for every native RPC. The qualified PIN-free
installer route still uses Bluetooth and does not establish PIN-free Wi-Fi setup.

No host, Wi-Fi setting, update-check, logging setting or firmware was changed
while the owner resumed mowing. An address-filtered Bluetooth discovery can
identify an opportunity to read while the mower naturally passes the PC;
the reader itself sends no movement request. Such a short capture would not
establish whole-lawn connectivity or a sustained sample rate.

November 6: the [onboard logger and authenticated receiver](440IQ_ONBOARD_LOGGING.md)
have checked ARM buffering, segment recovery and upload framing. The app shows
accepted uploads and exports their raw history. Physical deployment still needs
a native scheduler, durable storage and a dedicated radio route. The Main proxy
resolves the eight named backend sockets. WifiBle separately declares auxiliary
TCP serial interface IDs, with global server controls at Advanced access.
Independent routing and data-only access still need verification.

## Preferred direction

Build a bounded onboard observation buffer with a dedicated read-only Wi-Fi
export path. Buffering keeps PC availability and wireless coverage out of the
measurement loop. It should preserve sensor acquisition timing and explicit
gaps/overruns rather than drawing a continuous path through missing records.

The observation format should include a boot/session identifier, sequence,
monotonic acquisition time, matched coordinate frame, pose and uncertainty,
orientation and quality, wheel motion, blade feedback and relevant state.
Network receipt time is separate. Transfer must resume without duplicates,
report lost records and keep data from different boots/origins distinct.

A dedicated telemetry route should avoid the update-check lifecycle and expose
only sensor data, with device/PC authentication and bounded resource use. Its
buffer size, retention, storage wear, CPU time and behavior during motion,
charging, network loss and reboot need qualification. It must not depend on a
permanently open unrestricted firmware/file RPC channel.

Each fixed installer pair qualifies its own image. A permanent onboard logger
needs its own matched restore, stopped-state installation and controlled
normal-mowing trial. Commissioning can happen near the PC. Routine collection
should work beyond Bluetooth range.

## Existing odometry is a starting point

The model already contains public `WheelDeadReckoning.GetWheelPose` and
`WheelImuFuse.GetPose` getters. Their raw scales/reference axes and clock
semantics are not documented by the scalar types, so they are not yet converted
into position estimates. The separate `DeadReckoning` interface and its log
strings concern trapped/complex-area monitoring; that name does not prove
the requested boundary-aware continuation through satellite outages exists.

Investigate and validate these existing sources before implementing another
estimator. The requested slope-map constraint and uncertainty-dependent
continuation horizon remain in the [feature roadmap](440IQ_FEATURE_ROADMAP.md).

The [native collector read](440IQ_NATIVE_COLLECTOR.md) copied five configurations
and one saved compressed CBOR log. Position/tilt/speed data are present, with
uneven timing and no measured blade speed or wheel counters in this file.

The November 5 finite trial used a temporary management extension to save
12 complete stationary samples. The log survived the exact firmware restore
and matched a second Bluetooth read.
[Finite recording evidence](verification/native-collector-recording-2026-11-05.json)

## Saved log over a native Wi-Fi login

The November 5 two-file trial saved 24 samples, including at least five while
the PC's Bluetooth link was closed. Both files matched after the exact firmware
restore. [Two-file recording evidence](verification/native-collector-split-2026-11-05.json)

After the restore, the PC received the 325-byte first segment over the mower's
existing private-LAN FOTA connection. Setup used one owner PIN through the masked
local form and Bluetooth. The listener accepted the verified mower IP and
checked the native version and serial. The mower authenticated the PC on the
Wi-Fi link using a fresh native RSA service challenge. The link transitioned from
login level 0 to 2 for the read and returned to 0 at logout.

The reader opened the existing file read-only with `4826/2`, read at most 128
bytes per `4826/4` request, verified EOF, then closed it with `4826/3`. The PC
matched the whole-file SHA-256 to the Bluetooth copy and reread the saved PC
file after flushing it to disk. The Husqvarna endpoint was restored and verified
over Bluetooth. The listener used an existing Windows firewall rule and closed
after the test. [Reader source](../firmware-research/wifi_saved_collector_log.py),
[physical verification](verification/native-collector-wifi-log-2026-11-05.json)

The LAN connection used plaintext TCP with a native service login. The verified
file hash came from the earlier Bluetooth read. This tests one owner-initiated
transfer. Continuous upload needs a dedicated connection with device and PC
authentication, acknowledgements, and operation outside Bluetooth range.
