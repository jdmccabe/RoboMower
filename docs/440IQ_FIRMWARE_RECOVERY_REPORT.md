# Husqvarna 440 iQ firmware and control recovery

**Investigation date:** 2026-09-11  
**Safety boundary:** No factory reset, map deletion, profile deletion, or work-area mutation was performed.

**October30 reverse-engineering update:** The complete main-MCU image was acquired,
and an owner-signed fixed diagnostic/restore route has passed with the Pico fully
disconnected. Packages were delivered over Wi-Fi; Bluetooth controlled installation
and verified the complete image. The exact owner-enabled baseline is restored,
and the owner confirmed a responsive home screen. The original mowing lockup is still
unresolved. See [current results](440IQ_FIRMWARE_BACKUP_AND_PROGRAMMING.md). The
findings below retain their September11 investigation context.

## Findings

The mower does use Firmware Over The Air (FOTA), and a firmware transfer can
temporarily prevent it from leaving the charging station. Husqvarna says a normal
download takes about 15–30 minutes. The public API describes `FOTA` as a planner
restriction that is removed when transfer finishes.[1][2]

The evidence does not support a single firmware update being stuck all summer:

- The mower's message history records error code 160, **Firmware has been
  updated**, on 2026-07-18.
- During testing on 2026-09-11, `ResumeSchedule` was accepted, then the mower
  reported `RESTRICTED` with reason `FOTA` and returned to `STOPPED`.
- Later the same day the FOTA restriction was gone. A single finite 30-minute
  `Start` request was accepted and briefly reported `IN_OPERATION`, then returned
  to `STOPPED` with error code 0 and no planner restriction.

This shows two separate blockers. A FOTA transfer did briefly block mowing, but
the current repeatable blocker is `STOPPED`. Husqvarna defines that state as
requiring manual action. If the physical STOP button was pressed, remote restart
is deliberately disabled for safety.[1][3]

The public Automower Connect API does not expose the installed firmware version,
available version, download progress, update cancellation, firmware installation,
firmware download, rollback, or flashing. Its published OpenAPI has status and
control resources but no firmware endpoint.[1] I also found no official public
download for the 440 iQ firmware package. The supported owner path is the
Automower Connect app; the supported service path is Husqvarna support or a
dealer.

## Map and configuration backup

A read-only backup was completed before any further mower command. It is stored
under:

`connect/private/backups/20260911T124010Z`

It contains:

- the complete mower resource;
- three work-area records plus each individual work-area resource;
- the stay-out-zone collection returned by the API;
- profile list and active profile;
- the 50-message diagnostic history;
- the EPOS site map as a 24,529-byte SVG;
- a manifest with endpoint, HTTP result, and SHA-256 hash for every file.

All 10 downloaded resources passed a fresh SHA-256 verification. The backup is
ignored by source control because it contains exact lawn geometry, mower identity,
and position history.

There is an important limitation: Husqvarna exposes map downloads but no public
map-upload or complete restore operation. These files protect the geometry and
settings as reconstruction and support evidence; they are not a one-click restore
package. This is another reason to avoid factory reset.

## What the firmware process should look like

Husqvarna's documented process is:

1. `Check for firmware updates` is enabled by default under **More > My mowers >
   Mower details > Overview**.
2. The mower checks weekly. When an update is available, the download starts
   automatically and the mower remains parked, normally for 15–30 minutes.
3. A display-and-jogwheel mower should show download progress. The phone app
   should notify the owner.
4. After the download finishes, the owner selects **Install firmware update** in
   the app. The mower temporarily disconnects and reconnects when complete.
5. A critical security update can install automatically after a seven-day window.
   Ordinary updates can be deferred.[2]

The 440 iQ has cellular, Wi-Fi and Bluetooth connectivity. Wi-Fi is not required
for ordinary operation on this model, but a strong signal at the charging station
can speed firmware downloads.[4]

Husqvarna's latest published release note for the 410iQ/420iQ/440iQ identifies
`5470181-06A_P21NA-Swpkg_112.2`, released in June 2026. It lists EPOS improvements
and general fixes and calls the release highly recommended, not mandatory. This
is an official Australian page for the same hardware family, so the version must
still be compared with what the US app offers for this mower.[5]

The current 2026 operator manual for the 410iQ/420iQ/440iQ confirms the same
owner-facing model: the product automatically downloads new firmware, the app
notifies the owner when an installation is available, and the download can use
cellular or Wi-Fi. The manual does not provide a package URL, USB image, or
owner-facing recovery flasher.[11]

The generic Husqvarna article listing FOTA-capable models currently omits the
440 iQ. That list conflicts with the 440 iQ product specification, its manual,
its model-specific release note, and the live API's `FOTA` restriction. The
model-specific evidence is stronger; the generic list appears incomplete.[4][6]

## What “get the actual firmware” means

There are four possible delivery paths, with very different access and risk:

| Path | What is available | Can it load a 440 iQ image? | Assessment |
|---|---|---|---|
| Automower Connect app | FOTA check, download, and install notification | Yes, when Husqvarna assigns an update to this mower | Supported owner path; the package itself is not exposed as a file |
| Public Automower Connect API | Status, planner restrictions, actions, settings, maps and diagnostics | No documented firmware download, cancel, install, rollback or flash operation | Useful for proving `FOTA` versus `STOPPED`, not for repairing firmware |
| Husqvarna support/dealer service tooling | Protected service-site downloads and AutoCheck 3 diagnostic/update workflow | Yes, subject to the dealer's model and region permissions | Realistic supported path for a forced clean install; requires dealer credentials and a wired service connection |
| Unofficial package extraction or reverse engineering | No verified public 440 iQ image or signing/flash procedure was found | Not safely or supportably | Do not try; an unverified image or interrupted flash could disable the mower |

Husqvarna's service bulletin says AutoCheck 3 is downloaded from its protected
Support site, and that the local aftersales organization grants access and
capabilities. A Husqvarna workshop manual reproduced by Manualslib describes
AutoCheck 3 firmware updates over Bluetooth and USB, with USB recommended for
speed. Those documents establish the dealer/service route, but they do not
guarantee that every AutoCheck release supports the newer 440 iQ; the dealer
must confirm the exact product and region before starting. [12][13]

The practical request is therefore a **wired AutoCheck 3 diagnostic and official
reflash**, with an explicit instruction to preserve the EPOS map, work areas,
stay-out zones and profiles. Ask the dealer to compare both the mower and
charging-station versions with the package assigned to this serial number, and
to clear/reassign any stale FOTA job before reflashing. The public release note
gives a candidate family version (`5470181-06A_P21NA-Swpkg_112.2`), but Husqvarna
must verify the correct regional package and component set.[5]

## What the current symptom does and does not prove

The 2026 manual calls a generic **Temporary problem** a possible electronic or
firmware problem: update through FOTA, restart, and contact a service center if
it continues. It separately defines **Invalid firmware configuration** as
firmware not updated and directs the owner to check for the latest version in
the app and then contact service. The diagnostic history saved from this mower
contains no code 134 (invalid firmware configuration); it does contain code 160
(firmware has been updated) once. That makes a firmware defect possible, but it
does not prove that firmware is the cause of the recurring `STOPPED` state.[11]

The live sequence is consistent with two different conditions: a short-lived
`FOTA` planner restriction did occur, and after it cleared the mower still
returned to `STOPPED` with error code 0. That second result points at a local
manual/safety state, EPOS/navigation condition, or intermittent electronic
fault as well as a possible stale update job. A reflash is reasonable after the
dealer checks the backend assignment, but it should not be treated as a proven
repair until those other states are captured.

## Diagnostic history

The API returned the latest 50 mower messages. The errors are spread from May
through August 2026:

| Code | Official description | Count |
|---:|---|---:|
| 93 | No accurate position from satellites | 15 |
| 15 | Lifted | 7 |
| 78 | Slipped | 6 |
| 25 | Cutting system blocked | 5 |
| 123 | Destination not reachable | 5 |
| 110 | Collision sensor error | 3 |
| 20 | Wheel motor blocked, right | 2 |
| 1 | Outside working area | 2 |
| 10 | Upside down | 2 |
| 80 | Cutting system imbalance warning | 1 |
| 160 | Firmware has been updated | 1 |
| 37 | Charging current too high | 1 |

The most common cluster is EPOS/navigation related: inaccurate satellite
position plus unreachable destination accounts for 20 of 50 messages. Mechanical
interruption messages are also frequent. FOTA can explain a short parked period,
but it cannot explain all of this history. The satellite/reference-station setup,
transport paths, cutting deck, right drive wheel, and collision/lift sensors all
deserve inspection after remote start is unlocked. Husqvarna also lists lost
satellite correction data and reference-station communication as reasons a
wire-free mower will stop.[3]

## Recovery options, in order

### 1. Clear the current local STOP condition

This is the highest-probability immediate fix because the live API ended in
`STOPPED` with no error and no FOTA restriction.

1. Make sure the mower and blade area are clear of people, pets, tools and debris.
2. At the mower, press the jog wheel to wake the display, press STOP, enter the
   PIN, select the start symbol, then choose **Start according to schedule**.
3. Watch it leave the station and begin the intended work area. If it stops, note
   the exact display/app message before clearing it.

Husqvarna documents these steps and states that some local safety states cannot
be cleared remotely.[7] A finite `FORCE_MOW` command was already sent during the
test; it was limited to 30 minutes and will expire automatically.

### 2. Restart without resetting

If there is no firmware-update message or pulsing update indication, perform a
normal power cycle: use the jog wheel to choose **Power off**, then hold the jog
wheel for three seconds to restart. A restart does not erase settings.[7]

If the display explicitly says **Firmware update**, wait 30 minutes and do not
interrupt it. Restart only if that screen is still stuck after 30 minutes; this
is Husqvarna's published recovery step.[8]

### 3. Stop optional future firmware checks

In the phone app, open **More > My mowers > Mower details > Overview** and turn
off **Check for firmware updates**. This is the only owner-facing control I found
for suppressing optional update discovery.[2]

Husqvarna does not document whether this cancels a transfer already underway or
clears a stale cloud-side FOTA job. It also says critical security updates can be
installed automatically. Use the read-only monitor below to determine whether
the `FOTA` restriction recurs after the option is disabled.

### 4. Complete the offered update through the app

If the app shows an update:

1. Record the currently installed version first.
2. Put the mower in its charging station and charge it.
3. Provide stable 2.4 GHz Wi-Fi coverage at the station if possible; the mower
   can also use cellular, but Wi-Fi can speed the transfer.[2][10]
4. Select **Install firmware update** and leave the mower powered and docked.
5. If installation fails, follow Husqvarna's sequence: restart, reconnect over
   Bluetooth, re-check the version, and retry installation once if it is still
   pending.[2]

There is no safe way in the public API to force this operation. Do not interrupt
an active installation or install firmware found on an unofficial site.

### 5. Prove whether FOTA is recurring

The project now includes a privacy-safe monitor. It records state, activity,
planner restriction, error code, battery and timestamps. It deliberately omits
GPS coordinates and serial numbers:

```powershell
cd F:\repos\RoboMower\connect
.\.venv\Scripts\python.exe monitor_mower.py MOWER_ID --samples 120 --interval 60
```

This produces a two-hour NDJSON log under `connect/private/diagnostics/`. A
recurring pattern of `FOTA` entries lasting longer than 30 minutes is strong
evidence of a failed or stale firmware-delivery job.

### 6. Escalate with precise requests

Call Husqvarna Automower Support at **833-991-ROBO (7626), Monday–Friday,
9 a.m.–6 p.m. Eastern**, or take it to a dealer.[9] Ask them to:

- inspect the mower and backend for a stuck FOTA assignment or download loop;
- confirm the firmware package currently assigned to this serial number;
- compare the installed mower and charging-station firmware with the current US
  release;
- clear and reassign the FOTA job if it is stale;
- perform a wired service diagnostic and firmware reflash if FOTA cannot finish;
- preserve the EPOS site map, work areas, stay-out zones and profiles;
- avoid factory reset unless they can first provide a supported restorable map
  backup and obtain your specific approval.

For the firmware portion, use this exact wording if helpful:

> Please verify the installed firmware on the mower and charging station and the
> firmware package assigned by the Husqvarna backend. Check for a stale or
> repeatedly failing FOTA job, clear or reassign it, and use the authorized
> AutoCheck 3 wired service procedure to install the correct official package if
> needed. Preserve the EPOS site map, work areas, stay-out zones and profiles;
> do not factory-reset, delete areas, or reinstall the map without my separate
> written approval.

Suggested description:

> My Automower 440 iQ repeatedly refuses remote starts. On September 11 the
> Automower Connect API briefly reported planner restriction FOTA, then cleared
> it. A later Start request was accepted and briefly entered IN_OPERATION, but
> returned to STOPPED with error code 0 and no planner restriction. The mower
> history records firmware updated on July 18. Please check for a stale FOTA job,
> confirm the assigned and installed firmware versions, and reflash through the
> supported service tool if needed. Do not factory-reset or erase the EPOS map,
> work areas, stay-out zones or profiles.

### 7. Inspect the non-firmware causes

After the local STOP state is cleared, address the repeated errors instead of
assuming firmware explains them all:

- confirm the reference station is powered, mounted rigidly, and has a clear sky
  view;
- inspect the work-area and transport-path geometry around the 15 satellite and
  five destination failures;
- clean and inspect the cutting disc, right drive wheel, lift/collision sensors
  and chassis movement;
- replace all blades and screws as a set if the imbalance warning returns;
- have a dealer inspect the charging system if code 37 returns.

### 8. Network blocking is a poor workaround

Blocking Husqvarna endpoints at the router could prevent a download, but it can
also remove cloud control and may affect cloud-assisted EPOS operation. It does
not guarantee that a cloud-side FOTA restriction will clear. Disconnecting during
installation can make the problem worse. This option should only be considered
as a short diagnostic after confirming the mower uses a local reference station,
and never while an update is active.

### 9. Direct firmware download or custom flashing

No public 440 iQ firmware binary, checksum, signed package, or documented flashing
protocol was found. The application API has no firmware methods. A forced owner
flash therefore is not currently a practical or supportable path. The only
documented way to obtain a package outside the app is through the protected
Husqvarna service/dealer tooling. A dealer-side diagnostic/reflash is the
realistic way to force a clean official install.

Do not accept a random “firmware download” from a forum or attempt to bypass
dealer authentication. The public release-note version is metadata, not a
flashable file, and an image for another region, charging station, or hardware
revision could fail validation or brick a controller. Keep the read-only backup
and its manifest as evidence for the service visit; it cannot itself restore
the map through the public API.

Replacing the controller with an open mower stack remains a separate, reversible
hardware project. It does not repair the OEM cloud/FOTA state and should wait
until the existing mower is diagnosed and its safety interfaces are fully mapped.

## Files and commands added

- `connect/backup_mower.py` downloads all available read-only configuration and
  map resources.
- `connect/verify_backup.py` verifies the backup against its SHA-256 manifest.
- `connect/monitor_mower.py` records privacy-safe intermittent state evidence.

To verify the protected backup again:

```powershell
cd F:\repos\RoboMower\connect
.\.venv\Scripts\python.exe verify_backup.py .\private\backups\20260911T124010Z
```

## Sources

1. [Husqvarna Automower Connect API: status descriptions and error codes](https://developer.husqvarnagroup.cloud/apis/automower-connect-api?tab=status%20description%20and%20error%20codes)
2. [Husqvarna: How to update your Automower firmware](https://us-support.husqvarna.com/en/automower/KA-01099)
3. [Husqvarna: Automower will not start or keeps stopping](https://us-support.husqvarna.com/en/automower/KA-01503)
4. [Husqvarna 440 iQ product specifications](https://www.husqvarna.com/us/robotic-lawn-mowers/automower-440-iq/)
5. [Husqvarna: latest 410iQ/420iQ/440iQ firmware release](https://www.husqvarna.com/au/support/husqvarna-self-service/what-s-new-in-the-latest-firmware-update-for-automower-410iq420iq-and-440iq-ka-70411/)
6. [Husqvarna: models that support FOTA](https://us-support.husqvarna.com/en/automower/KA-01594)
7. [Husqvarna: How to restart or reset Automower](https://us-support.husqvarna.com/en/automower/KA-01096)
8. [Husqvarna: frozen display and stuck firmware update](https://us-support.husqvarna.com/en/automower/KA-70404)
9. [Husqvarna US Automower Support Center](https://www.husqvarna.com/us/automower-support-center/)
10. [Husqvarna: Automower Wi-Fi requirements and FOTA](https://us-support.husqvarna.com/en/automower/KA-70106)
11. [Husqvarna 2026 operator manual for 410iQ/420iQ/440iQ](https://content.tdr.dss.husqvarnagroup.net/pub000104398/doc000258616)
12. [Husqvarna Service Bulletin B1180002A-07: AutoCheck 3 access and installation](https://content.tdr.dss.husqvarnagroup.net/pub000090409/doc000209945)
13. [AutoCheck 3 workshop-tool procedure (Husqvarna manual reproduction)](https://www.manualslib.com/manual/2055962/Husqvarna-Automower-405x.html?page=15)
