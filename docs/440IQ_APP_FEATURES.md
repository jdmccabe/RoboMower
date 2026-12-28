# RoboMower app: complete screen feature list

Updated December 28, 2026. Platform: responsive React/TypeScript progressive web app,
with a Python/FastAPI service and SQLite observation storage on the PC.
Windows is the first target; the same interface adapts to Android.

This is the target inventory for the 440 iQ, including capability-dependent
Automower Connect functions and the requested upgrades. It is not a claim of
complete vendor-app parity today. Individual mower/firmware support must be
checked, and unsupported options should be explained or hidden.

For actual completion and missing owner/field tests, use the
[November 19 completion review](440IQ_FEATURE_ROADMAP.md#completion-review-and-stopping-point-november-19).
Implementation stages below are not end-to-end acceptance results.

**Available** means implemented in this starter. Owner cloud connection and
display of actual cached areas/schedules are verified; continuous live
recording is not yet qualified. Fixed public Bluetooth location reads and
registered mower/station markers are verified on the owner Main 112.3 mower.
General Bluetooth control, mower Wi-Fi configuration, map editing, driving
remain incomplete. Fixed firmware job and file-delivery controls are software-qualified,
with owner execution pending. Fixed cloud controls have contract and browser coverage;
hardware outcomes are recorded per capability. See [control boundaries](440IQ_APP_CONTROLS.md).

The app runs on this PC at `http://127.0.0.1:8321`. Opt-in phone access uses
authenticated HTTPS over a private network while the PC service runs.
See [phone setup](../app/README.md#phone-access). Android installation and
field connectivity still need device tests.

The example lawn and heat maps are synthetic previews, never real coverage
or sensor evidence. The recorder stores received observations, preserves
source timestamps and keeps sample/real-mower histories separate.

Overview combines the EPOS map, object controls and saved layers.
Its object list enables/disables supported work areas and synchronized zones.
The owner cloud currently returns no controllable zones; those boxes stay unavailable.
Path editing and a cutting trace remain unavailable. Maintenance-point parking uses
the normal vendor-app cloud route; physical arrival is not independently verified.
Planning, calibration and map revisions are retained under Map tools.
It does not substitute the example lawn if download fails. Nearby position
overlays show source, age and reported accuracy, with timestamped GPS fallback
when RTK is unreliable. See [location protocol and limits](440IQ_MAP_LOCATION_READ.md).

The app also keeps a PC-local alert inbox, observed event/job history and
display/notification preferences. Desktop notifications default off and need
browser permission. Gaps and unknown job starts remain explicit. See
[events, alerts and preferences](440IQ_APP_ACTIVITY.md).

The Firmware screen reads Main/package versions and board inventory through
fixed public Bluetooth operations. Historical research image verification
is shown separately; the current flash image hash is not measured. See
[firmware inventory](440IQ_APP_FIRMWARE.md).

Mower & maintenance includes a fixed public battery/sensor health read.
Charge, health and battery-life fields remain separate, with signed current
and native temperature scaling preserved. See [health report](440IQ_APP_HEALTH.md).

Nearby mowing and accessory settings have a public snapshot, with reported
availability and unknown enum codes kept explicit. Seven PC edits include
lighting, timer, ECO, mower house and spot sensitivity, with preflight/readback
and optional Windows-encrypted owner PIN. Owner spot write/restore passed;
actual operator execution, other controls and mowing effects remain pending. See
[settings protocol](440IQ_NATIVE_SETTINGS.md).

## Overview

Map, mower controls and saved lawn layers.

| Feature | Behavior | Stage | Access |
| --- | --- | --- | --- |
| Mower status and battery | Current activity, operating state, battery, area and restriction reason when reported. | Available in this starter | Cloud |
| Connection and data age (upgrade) | Show source, receipt time, vendor timestamp and unknown or stale values explicitly. | Available in this starter | App |
| Mower selection | Switch between mowers returned by the connected account. | Available in this starter | Cloud |
| Mow, pause and park | Timed start, selected-area start, resume schedule and park options with separate API and status results. Park distinguishes travel, stops and charger reports. | Available in this starter | Cloud |
| Park at maintenance point (upgrade) | Send the mower to its saved maintenance point through its normal cloud connection without nearby Bluetooth. Track reported mode, travel and parking separately from physical arrival. | Live owner request accepted; leaving and stopped-in-garden reports in POI mode verified. Physical location remains a separate check. | Existing account; normal vendor-app cloud route |
| Current job and next start | Reported current area and progress, next start on the mower clock, schedule override and nonzero charging estimate when available. | Available in this starter | Cloud |
| Actionable attention card (upgrade) | Explain reported faults/stops, link to recovery details and preserve a fresh observation without clearing the state. | Available in this starter | App |
| Alerts and notifications | Persistent inbox for reported faults, area completion, charging, update state and prolonged satellite search; optional desktop alerts with quiet hours. | Available in this starter | App |
| Read-only EPOS installation map | Download and view all exported work-area boundaries, exclusions and connecting routes; zoom, pan, toggle layers and inspect. | Available in this starter | Cloud |
| Nearby mower and station markers | Read the mower, installed dock and EPOS reference over Bluetooth using verified map coordinates; show age, RTK/GPS quality and accuracy, with optional 30-second updates. | Available in this starter | Cloud/local bridge |
| Create and edit work areas | Name, reshape, add or delete areas with a revision history and geometry backup. | Needs protocol/firmware research | Local bridge |
| Per-area mowing settings | Edit reported area name, enable state, height, base direction and direction rotation using supported cloud fields; preserve newer changes made elsewhere. | Available in this starter | Cloud/local bridge |
| Advanced area patterns and overlap | Switch between random and systematic patterns and change overlap using separately qualified nearby operations. | Needs protocol/firmware research | Local bridge |
| Contour fill preview (upgrade) | Preview nested loops and forward links on a registered EPOS work area. Compare modeled cut, repeated passes, travel and separate runs with stripes using shared clearance and cutter width. | PC preview and comparison available | App |
| Concentric contour mowing (upgrade) | Qualify cutter clearance, turn radius and transitions between loops. Compare observed turnaround and stuck counts with stripes. | PC models available; field and onboard execution pending | App and firmware |
| Enable or disable stay-out zones | Use the Overview object list to enable or disable existing synchronized stay-out zones. Check the reported state after each request. | Fresh identity, installation, synchronization and enable-state checks. Contract and browser fixtures passed. Owner cloud returns no zones; its zone controls remain unavailable. | Cloud |
| Stay-out zones | Create, edit and temporarily enable exclusions, including scheduled restrictions where supported. | Needs protocol/firmware research | Cloud/local bridge |
| Transport paths and maintenance points | Create, edit, enable and inspect route width, docking connections and service destinations. | Needs protocol/firmware research | Local bridge |
| Mowable grass paths (upgrade) | Draft a separate work area from a selected grass section of a transport path. Compare modeled cutting, approach, and exit routes for a stripe visit. Review clockwise appDrive waypoints. | Draft and visit estimates with transport exit available. Field creation and mowing verification pending. | App and appDrive |
| Drive while mapping | Nearby manual driving, waypoint capture and clear connection-loss behavior for installation. | Needs protocol/firmware research | Local bridge |
| Saved map versions and comparison (upgrade) | Compare retained exports and inspect added, removed or changed geometry and route objects; preserve the current map and state coordinate-frame limits. | Available in this starter | App |
| Ground notes and temporary hazards (upgrade) | Save map-bound wet spots, roots and obstructions with radius, expiry, revision protection and explicit repositioning after a map change; no routing change. | Available in this starter | App |
| EPOS and dock installation | Inspect setup, reinstall dock or reference station, and configure supported correction sources. | Needs protocol/firmware research | Local bridge |
| Route preview and problem overlays (upgrade) | Compare possible routes using incident and terrain layers before applying a change. | Needs protocol/firmware research | Firmware |
| Reported-fault GPS heat map (upgrade) | Archive downloaded messages and map classified trapped, chassis-collision, docking and position-fix reports in 5 m cells, with date/category filters and unlocated reports kept explicit. Outage duration and physical event rates remain unknown. | Available in this starter | Cloud |
| Separate incident heat maps (upgrade) | Group fresh trapped, dock and chassis collision reports into episodes. Map stationary readings within each reported span and keep episodes with unknown locations visible. Add verified radar avoidance when available. | Cloud fault episodes and stationary cells available. Radar and field exposure pending | Cloud / PC archive |
| Satellite outages over ten minutes (upgrade) | Track cloud-reported search spans longer than 600 seconds. Show eligible prior position reads and their accuracy in 2 m cells. Keep unlocated searches visible. | History and map implemented; continuous field coverage pending | Cloud and local bridge |
| Native sensor capture and history (upgrade) | Capture fixed public orientation, pose, wheel and measured blade readings over Bluetooth; retain per-getter timing, unit checks, map/source guards and private exports. Terrain/cutting qualification remains separate. | Available in this starter | Local bridge |
| Saved Wi-Fi collector files (upgrade) | Review verified archived tilt readings and native clock intervals for the selected mower on Terrain & incidents and Cutting coverage. | Available in this starter | PC archive |
| Stationary steepness map (upgrade) | Reference-checked roll and pitch estimates in one-metre cells, with EPOS frame checks, repeat observations and conflicts. | App implemented; field calibration pending | Local bridge |
| Downhill direction and slopes while mowing (upgrade) | Estimate downhill direction from repeat stopped captures. Qualify moving observations against acceleration and turn effects before using them in routes. | Stationary direction estimates available. Field and moving surveys pending | Local bridge |
| Bounded dead reckoning (upgrade) | Replay simulated speeds or saved motion, check stopping clearance, and compare wheel signs and turn direction against saved poses. | PC replay and direction checks available. Field motion, terrain correction and onboard behavior pending | App and firmware |
| Time and exposure filters (upgrade) | Filter saved events by date. Compare sampled travel and observed entries at fault cells, and matched searches per distance across same-origin map edits. | App comparison available; continuous exposure and field rates pending | App |
| Detour comparison (upgrade) | Compare the shortest preview with an alternative around dated searches, fault reports, observed episodes and steep terrain. Keep the shortest route when the detour is blocked. Show unknown distance and estimated peak directional slopes. | PC preview available. Field route validation pending | App |
| Learned route preferences (upgrade) | Use incident and terrain evidence to prefer better approaches while preserving allowed boundaries. | Needs protocol/firmware research | Firmware |
| Sensor calibration checks (upgrade) | Save a level and measured-incline calibration with a second-heading check. Qualify the heading reference before routing. | App implemented for stopped captures; field checks pending | Local bridge |
| [Yard simulator](YARD_SIMULATOR.md) | Compare original and slope-aware routes, save partial simulated cuts, test keep-out edits and continue oldest areas first. Measure missed grass, repeat cuts, travel and turns at up to 3,600× playback. | PC geometry with the shared ARM route policy and logger. Compare grip, alternate turns and detours. Inspect deferred grass and simulate a second trip after grip improves. Stock navigation and field traction remain unverified. | PC only |
| Coverage / visit-age map (upgrade) | Color whole 1 m tiles by latest mower visit, independent of blade state. Hour/day age scale and hover/tap elapsed time. | PC implementation; automatic Wi-Fi history refresh. [Details](APP_LAST_CUT_MAP.md) | App / Wi-Fi receiver |
| Uncut and uncertain ground (upgrade) | Leave unobserved ground and gaps blank. Distinguish verified missed strips after whole-area sampling is qualified. | Unknown ground shown; field coverage pending | App |
| Progress across area edits (upgrade) | Keep spatial cut history across same-origin polygon changes. Show added ground as unknown and exclude removed ground. | App preview implemented; mower-side resume pending | App and firmware |
| Resume after charging or interruption (upgrade) | Retain unfinished work across ordinary restarts and charging without restarting the whole region. | Needs protocol/firmware research | Firmware |
| Oldest-cut-first planning (upgrade) | Preview older recorded cuts in date order, protect recent cuts and show unknown ground separately. Compare fitted starts under one travel limit for approach and mowing. | App total-travel preview available; onboard planning pending | App and firmware |
| Coverage comparison and export (upgrade) | Compare qualified saved cuts in two UTC date windows. Inspect the evidence, see what carries across compatible map edits and download the derived layers. | PC comparison and export available. Field coverage qualification pending. | App |
| Coordinate-origin changes (upgrade) | Explicitly migrate or invalidate history if the EPOS origin changes. | Needs protocol/firmware research | Local bridge |

## Schedule & jobs

When to mow, which areas to prioritize and what is next.

| Feature | Behavior | Stage | Access |
| --- | --- | --- | --- |
| Weekly schedule | Read the schedule returned with the mower resource, with explicit missing-data handling. | Available in this starter | Cloud |
| Edit recurring schedules | Add, copy, disable and remove recurring windows in mower-local time, scoped per area where supported, with concurrent-edit protection. | Available in this starter | Cloud |
| One-off mowing and overrides | Start the mower or a selected existing area for a duration, or restore the saved schedule. | Available in this starter | Cloud |
| Area order and priorities (upgrade) | Prioritize selected areas, unfinished work or the oldest verified cut locations. | Needs protocol/firmware research | Firmware |
| Recommended mowing time | Estimate weekly operating time from area and model capacity, saved progress or a measured duration. Preview free windows in the selected area's local draft before saving. | Available in this starter | App |
| Jobs and completion history (upgrade) | Observed mowing windows with area switches, charging/interruption reports and explicit unknown starts or observation gaps. | Available in this starter | App |
| Temporary calendar exceptions (upgrade) | Pause for events, maintenance or weather, with an explicit expiry and resume policy. | Immediate and scheduled holds available. Live outcomes pending. | App |

## Recovery

Understand stops and remove unnecessary visits to the mower.

| Feature | Behavior | Stage | Access |
| --- | --- | --- | --- |
| Reported stop details (upgrade) | Display state, error code, restriction and cloud confirmability without guessing the physical cause. | Available in this starter | Cloud |
| Condition and fault catalogue (upgrade) | Search the inspected Main 112.3 message catalogue, direct Manual action required conditions and native fatal/confirmable policy. Physical clear conditions remain unqualified. | Available in this starter | App |
| Acknowledge a cleared error | Acknowledge only the same currently confirmable error; it does not also start mowing. | Available in this starter | Cloud |
| Resume without local acknowledgement (upgrade) | Remove unnecessary local-only start requirements after the blocking condition has cleared. | Needs protocol/firmware research | Firmware |
| Per-fault automatic recovery (upgrade) | Independent policy toggles, cooldowns, bounded retries and clear reasons when recovery is refused. | Needs protocol/firmware research | Firmware |
| Recover from satellite loss and known poor reception (upgrade) | Plan a short blade-off retreat to a recent good fix using wheel motion and inertial heading. Stop if the path or position is uncertain. Verify reception before resuming the original task, including return to charge. | Planned. PC replay and sensor comparisons are available. Autonomous movement is untested and disabled. | Firmware |
| Native start requirements (upgrade) | Read physical inputs, software latches and ownership to distinguish a missing acknowledgement from an active fault. | Public report verified on owner Main 112.3. Restricted readings require service access. | Local bridge |
| Saved STOP and Start comparison (upgrade) | Compare witnessed stopped and post-Start captures with original time windows, separate STOP inputs and latches, and individual start gates. | Historical comparison available. Current gate reads pending | PC archive |
| Preserve a failed state (upgrade) | Preserve a fresh cloud status and message report before resetting or acknowledging a failure; retain partial captures and the original clock meanings. Native logs remain separate. | Available in this starter | Cloud/local bridge |

## History & diagnostics

A trustworthy record of what the mower reported.

| Feature | Behavior | Stage | Access |
| --- | --- | --- | --- |
| Observation recorder (upgrade) | Explicitly start or stop cloud recording; preserve raw source timestamps and pause on a failed read. | Available in this starter | Cloud |
| Recorded observations (upgrade) | Inspect locally saved observations with demo and real-mower records kept separate. | Available in this starter | App |
| Export observations (upgrade) | Download the latest 100 observations as JSON or stream the complete selected-source history as JSON Lines. | Available in this starter | App |
| Mower message history | Download, archive and view reported message codes, severity, mower-clock timestamps and available coordinates; export the complete saved archive. | Available in this starter | Cloud |
| Unified event timeline (upgrade) | Inspect state changes, reported faults, observation gaps and app command outcomes by PC observation time; mower-clock messages remain separate. | Available in this starter | App |
| Sensor and health charts (upgrade) | Plot saved battery, orientation, motor, GPS and RTK fixes, satellite counts, correction-link readings and position accuracy. Inspect onboard uploads by boot session with separate acquisition and receipt clocks, sequence gaps and sampling intervals. | Archive charts available. Per-satellite signal strength pending. | PC archive |
| Diagnostic capture and replay (upgrade) | Export a bounded allowlisted diagnostic file with identifiers, coordinates and free text excluded; inspect its hash-checked data in a browser-only replay with no live controls. | Available in this starter | App |

## Automations

Rules that are visible, bounded and easy to turn off.

| Feature | Behavior | Stage | Access |
| --- | --- | --- | --- |
| Rain, frost and growth rules | Weather-based parking and schedule adjustments, distinct from the mower's own growth timer. | Rain and frost parking here. Review and apply growth adjustments in Schedule & jobs. | Cloud |
| Recovery policy dry run (upgrade) | Inspect acknowledgement checks against a current report, saved observation or archived state transition. Review freshness, fault clearance, STOP and earlier command outcomes. | PC simulation available. Live recovery rules pending | App |
| Rule editor and dry run (upgrade) | Save recovery drafts with a fault or Stopped trigger, optional battery minimum, action and expiry. Preview against a current or saved report. | Recovery drafts and simulation available. Additional rule types and live execution are separate features. | App |
| Recovery policy integration (upgrade) | Connect qualified per-fault policies with cooldowns, retry limits and notifications. | Needs protocol/firmware research | Firmware |
| Terrain and coverage rules (upgrade) | Set preferences for problematic ground and unfinished areas once firmware support is qualified. | Needs protocol/firmware research | Firmware |
| Smart-home integration | Document and add optional integration endpoints rather than requiring the vendor app for every routine. | Needs protocol/firmware research | App |
| Rule activity and disable switch (upgrade) | Explain why a rule ran or was skipped, detect conflicting rules and disable all automation quickly. | Scheduled parking outcomes, conflict checks and a pause switch for this PC. | App |

## Mower & maintenance

Mowing behavior, accessories and the health of the machine.

| Feature | Behavior | Stage | Access |
| --- | --- | --- | --- |
| Mower information and capabilities | Show the selected mower's name, model and advertised capabilities; absent values remain unknown. | Available in this starter | Cloud |
| Cutting height and gradual adjustment | Edit global height levels on compatible mowers or percentage height per work area; do not invent millimetre calibration. | Available in this starter | Cloud/local bridge |
| Gradual cutting-height adjustment | Integrate supported gradual height reduction, with actual model capabilities and units. | Needs protocol/firmware research | Local bridge |
| Mowing behavior settings | Patterns, spiral intensity, growth timer, object avoidance and ECO mode, conditional on model support. | Partly implemented: public snapshots and PC timer, ECO and spot-sensitivity controls with preflight/readback. Owner spot write/restore passed; operator execution, other behavior controls and mowing effects remain pending. | Cloud/local bridge |
| Headlights and accessories | Lighting schedule, error flashing, mower-house behavior and installed accessory settings. | Partly implemented: public snapshots, cloud lighting and PC native lighting/error-flashing/mower-house edits with optional encrypted owner PIN. Actual native operator execution and further accessory controls remain pending. | Cloud/local bridge |
| Headlight schedule | Edit the reported supported headlight mode, with current-value conflict protection. | Available in this starter | Cloud |
| Boundary and docking settings | Supported wire/guide search, corridor, reversing, exit and docking configuration where applicable. | Needs protocol/firmware research | Local bridge |
| Mowing profiles | Read and manage supported configuration profiles, with an explicit effect preview before activation. | Copy or rename the current profile, review a switch, and delete inactive profiles on supported mowers. | Cloud |
| Mowing and charging statistics | Operating totals, charging cycles and blade-use counters when returned by the mower. | Available in this starter | Cloud |
| Maintenance log and reminders | Keep source-separated records of blades, cleaning, seals, battery and service, with optional due-date reminders on this PC. | Available in this starter | App |
| Reset blade-use counter | Reset the reported blade-use counter after a blade-change confirmation, with a fresh matching counter check, single submission and newer cloud readback. | Available in this starter | Cloud |
| Battery and subsystem health (upgrade) | Battery condition, sensor diagnostics and board versions from qualified local reads. | Available: 12 public battery/temperature/orientation readings verified on the owner mower, plus board-version access. Health stays distinct from charge and capacity testing; the detailed battery-error packet remains unqualified. | Local bridge |

## Firmware

Understand installed changes and keep a verified restore path.

| Feature | Behavior | Stage | Access |
| --- | --- | --- | --- |
| Installed firmware and board inventory | Read actual versions and distinguish them from the last qualified research baseline. | Available: fixed public Main/package and board inventory read; 13 owner nodes verified. Historical image reference stays separate from the unmeasured current image hash. | Local bridge |
| Official firmware updates | Inspect offered versions, download or installation state and eligibility without silently updating. | Needs protocol/firmware research | Local bridge |
| Owner-signed firmware installation (upgrade) | Integrate qualified delivery, signature checks, staging, activation and complete image verification. | Fixed diagnostic/restore executor and separate authenticated Wi-Fi delivery reviews software-qualified. Owner app execution and Wi-Fi-only management remain unrun/pending. | Local bridge |
| Compatibility and power checks (upgrade) | Check exact board, image, changed sectors, battery and the matched restore before installation. | Fixed-pair signatures, full-image fingerprints and power/state report implemented and consumed by job review. Owner execution and current board/setup qualification remain pending. | Local bridge |
| Restore and installation history (upgrade) | Expose only qualified restores and retain results, hashes and unresolved failures. | Durable history, fixed restore executor, interrupted-job inspection and guarded local closure before activation integrated. Failed deliveries retain numeric write and storage details. Owner app execution and qualified post-stage recovery remain pending. | Local bridge |
| Custom firmware feature switches (upgrade) | Show supported PIN, recovery, path and planner options with version requirements. | Needs protocol/firmware research | Firmware |
| Additional image and recovery support (upgrade) | Qualify new sector sets and interrupted-write recovery separately from the existing fixed test worker. | Needs protocol/firmware research | Firmware |

## Connections

Connect the PC service and understand what each link can do.

| Feature | Behavior | Stage | Access |
| --- | --- | --- | --- |
| Cloud account connection | Connect with application credentials saved using Windows encryption, automatic reconnect and explicit success or failure feedback. | Available in this starter | Cloud |
| Owner account sign-in and sharing | Research supported consumer sign-in, account management and household sharing; developer credentials are the initial personal-use bridge. | Needs protocol/firmware research | Cloud |
| Separate example workspace (upgrade) | Explore the interface with clearly labeled synthetic data and no mower traffic. | Available in this starter | App |
| Disconnect or forget saved login | Stop recording and revoke the session token; keep the encrypted login or explicitly remove it with Forget saved login. | Available in this starter | Cloud |
| Nearby Bluetooth bridge | Pair through the PC service and expose only qualified local capabilities, not arbitrary RPCs. | Planned | Local bridge |
| Mower Wi-Fi and cellular settings | Inspect connectivity, add or change Wi-Fi networks and manage supported communication options. | Public Wi-Fi/cellular status, signal and counters implemented. Owner read, protected IP access and network edits remain pending. | Local bridge |
| EPOS connection and corrections | Inspect reference/cloud correction status, fix quality and supported source configuration. | Saved link and fix status available. Active-source identification and configuration pending. | Local bridge |
| Add and remove mowers | Provision, pair or unpair a mower and manage account association through supported flows. | Needs protocol/firmware research | Cloud/local bridge |
| Phone access to the PC service (upgrade) | Authenticated HTTPS access to the same responsive app with the PC as the mower bridge. | Opt-in private-network access. Install the PC’s trust certificate on the phone. | App |
| Telemetry beyond PC radio range (upgrade) | Qualify onboard buffering or another link so maps survive trips around the whole lawn. | Needs protocol/firmware research | Firmware |

## Settings & security

Preferences, access policy and data ownership.

| Feature | Behavior | Stage | Access |
| --- | --- | --- | --- |
| Screen-by-screen feature plan (upgrade) | Browse the complete target feature catalogue, with implemented, planned and research stages. | Available in this starter | App |
| Display and notification preferences | Save distance units, time format, timezone, interface size, reduced motion, alert categories and quiet hours on this PC; English interface. | Available in this starter | App |
| Optional PIN behavior (upgrade) | Read and change native Require PIN preference, and expose separately qualified custom PIN policy. | Public PIN-after-STOP preference read available. Policy edits and other PIN prompts need qualification. | Local bridge |
| Theft protection and GeoFence | Manage supported PIN, alarms, security events and GeoFence without silently disabling protection. | Public alarm and GeoFence snapshot available. Security changes remain pending. | Local bridge |
| Mower time, name and reset | Set supported general options and preview the exact effects of any reset. | Unicode name and literal clock read available; clock timezone unverified. Edits and resets remain pending. | Local bridge |
| Maps, settings and data backups (upgrade) | Export a bounded installation reference archive with maps, reported settings, cached details, maintenance, complete observations and SHA-256 hashes; exclude login credentials and firmware. | Available in this starter | App |
| History privacy and cleanup (upgrade) | Preview age-limited position redaction or observation/event deletion, then confirm the fingerprinted change; retain command IDs, maps, captures and other separately stored data. | Available in this starter | App |
| App access and device sessions (upgrade) | Pair a phone with a one-time code, revoke devices, and keep mower keys on the PC service. | Available in this starter | App |
| Help and support | Explain connection requirements, model limitations, diagnostics and project documentation. | Available in this starter | App |

## Implementation and validation order

1. Accept the first read-only PC session and recorder using the owner account.
2. Qualify local telemetry, actual map loading, cloud controls and schedules.
3. Implement cleared-fault acknowledgement and selected recovery policies.
4. Add incident and terrain observations, maps and measured route trials.
5. Add verified cutting history and progress that survives area edits.
6. Qualify mowable paths and additional onboard planner behavior.

Only a matched, separately qualified installer/restore may deploy a new
firmware behavior. The existing fixed-sector diagnostic route does not
establish arbitrary-image or interrupted-write recovery.

## Sources and scope

- Existing [cloud client and reference provenance](../connect/README.md).
- Captured Main 112.3 metadata, Android screen investigation and
  [manual-action catalogue](440IQ_MANUAL_ACTION_AND_RECOVERY.md).
- [Owner improvement requirements](440IQ_FEATURE_ROADMAP.md).
- [Official 410/420/440 iQ operator manual](https://content.tdr.dss.husqvarnagroup.net/pub000104398/doc000258616),
  sections 3 and 5; used to cross-check operation/accessory/security/setup categories.
- [React application guidance](https://react.dev/learn/build-a-react-app-from-scratch),
  [PWA installation](https://web.dev/learn/pwa/installation) and
  [secure-context requirements](https://developer.mozilla.org/en-US/docs/Web/Progressive_web_apps/Guides/Making_PWAs_installable).

Single source: `app/feature-catalogue.json`; regenerate this document with
`python app/scripts/feature-docs.py`. Use `--check` to detect drift.
