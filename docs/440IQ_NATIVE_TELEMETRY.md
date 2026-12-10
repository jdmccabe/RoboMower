# Native sensor capture for terrain and cutting coverage

November 3, 2026. The PC app has an explicit **Capture 3 sensor samples** control
on **Terrain & incidents** and **Cutting coverage**. It implements fixed public
Bluetooth reads and local history. Terrain calibration, verified cut footprints
and dead-reckoning navigation remain unqualified.

The first physical attempt timed out before identity verification and collected
zero samples. That failed report is preserved in ignored private storage; it
was not retried. The owner was asked to leave the mower awake, stopped and within
PC Bluetooth range, with phone Bluetooth off. No Pico, opening the mower or
motor disconnection is needed for these reads.

The owner then resumed mowing. A single 20-second, configured-address-only
Bluetooth discovery saw no mower advertisement; no second connection was
attempted. The mower was left mowing. The current app route requires Bluetooth;
[Wi-Fi and onboard-buffer findings](440IQ_TELEMETRY_TRANSPORT.md) describe how
to remove continuous Bluetooth proximity as a routine-logging requirement.

A separate November 4 [native collector file read](440IQ_NATIVE_COLLECTOR.md)
now provides 32 historical position records and 14 tilt responses. Those are
not a successful live run of this three-sample reader. They remain private
offline data, with uncalibrated timing and no terrain/cutting-map credit.

## Operation and persistence

Opening the screen and **Refresh saved sensors** read only SQLite/cache. A sensor
capture is a separate button press. It opens one Bluetooth session, verifies
the account-selected serial and exact Main version, reads four context getters,
then three batches of 25 sensor getters. There is a one-second pause between
completed batches. This is not a promised 1 Hz sampling rate. Every round trip
and complete batch records elapsed time.

The total child capture budget is 55 seconds; the PC subprocess limit is 70
seconds. A connection failure stops the attempt. Complete earlier batches may
be retained as partial, with the failure visible. No automatic sensor polling
or retry is enabled. The reader shares the existing nearby-position lock so
the two operations cannot use the mower radio concurrently.

Each getter retains UTC PC send/reply times, monotonic round-trip duration,
result code, raw integer value and native unit. A batch is sequential, not an
atomic sensor snapshot. IMU time is a raw 16-bit millisecond field; wraparound,
clock offset, acquisition lag and synchronization still need investigation.

Raw reports are in `app/private/telemetry/`. Accepted captures and normalized
readings are in SQLite, bound to the selected mower and map SHA-256. Capture IDs
are idempotent; the same ID with altered data is rejected. The UI displays up
to 150 samples from 50 captures for the current map. Complete private JSON Lines
export retains the raw and normalized records, including precise locations.
Reference backups include `native-telemetry.json` and its manifest hash, subject
to the existing 32 MiB total budget. Native history is retained by the existing
cloud-history cleanup operations and is explicitly listed as separate data.
Redacted diagnostic replay does not yet include native sensor captures.

## Saved measurement charts

Open **History & diagnostics → Sensor and health charts** to inspect the selected mower’s
saved readings. **Refresh saved chart** reads the PC archive. Use **Inspect
reading** to see each value, its clock and any evidence limits.

- **Cloud battery** uses the latest 100 observations on the PC receipt clock.
  The inspector also shows the mower status timestamp when recorded. Repeated,
  older, offline and untimed reports appear as isolated points. A gap over
  three minutes on either clock separates the plotted spans.
- **Nearby sensor captures** use each getter’s receipt time from up to 30
  identity- and schema-matched captures. Select roll, pitch, yaw, reported
  slope, blade speed, wheel or drive speed, or reported position accuracy.
  Captures stay separate. The chart shows limits from the recorded sensor and
  position checks. Position accuracy is the mower’s estimate.
- **EPOS positioning and corrections** shows GPS and RTK fixes and satellite
  counts, reported local and GPS accuracy, and each correction link's saved
  status and signal. Every point comes from a separate nearby capture. The
  GPS accuracy inspector shows the receiver fix time alongside the getter
  receipt. A reported zero stays visible. Failed getters leave gaps.
  [EPOS chart verification](verification/epos-history-2026-11-10.json)
- **Wi-Fi collector file** shows roll, pitch and reported slope from one verified
  file at a time, up to its latest 512 records. Ordered ticks use elapsed
  native time. A reset switches the axis to record order and retains each raw
  tick in the inspector. Sequence gaps and missing counters break the traces.
- **Onboard Wi-Fi uploads** shows saved records from one boot at a time. The
  inspector retains exact boot ticks and first PC receipt times. Sequence
  gaps, tick breaks and pauses are visible in the chart and sampling summary.

The EPOS chart reads up to 100 completed, identity- and version-matched captures
from the newest 256 files in the existing nearby archive. A reply with an
unverified getter timestamp appears as a limited point at capture completion.
The earlier 14-getter archive format is supported, with its three newer
measurements left unavailable.
Per-satellite signal strength remains unavailable. The reported reference-station
and cloud percentages describe their correction links.
[Husqvarna correction-signal guide](https://www.husqvarna.com/uk/support/why-does-automower-keep-stopping-epos-wire-free-signal-issues-ka-70353/)

Map calibration and cutting coverage use the checks below.
[Chart verification](verification/history-telemetry-charts-2026-11-10.json)

## Fixed protocol

Supported version: `40.16_Main-App-P21NA_112.3` only. The schema is checked against
the inspected original model SHA-256
`02854e2f6a71734f86e19d0a6849434e6bc3e3fe7ef35f8717ed7166df9753b6`.
The public runtime schema is
[`native_telemetry_schema.json`](../firmware-research/native_telemetry_schema.json),
SHA-256 `ec94f821f22655486646fea398dafb1627bc122f1624316e3c1be5479fc6d175`.
Runtime readers pin this exact schema. Other firmware or schema versions require
another audit. The complete original model remains private and is optional for
running the pinned reader.

| Group | Fixed getters |
| --- | --- |
| Installation context | LocalPosition.GetOrigin; ChargingStation.GetTowerPosition and GetDockingEntryPosition; Dimensions.GetCoordinate for cutting disc (index 1) |
| Pose bracket | LocalPosition.IsReady, IsReliable and GetCoordinate, before and after the sensor batch |
| Attitude | Orientation.GetOrientation, IsSensorOk and GetSlope |
| Local IMU | Imu.IsReady, IsReliable and GetOrientation, fixed local sensor index 0 |
| Motion | Driver.GetSpeed; WheelController.GetSpeed and GetRotationCounter for right index 0 and left index 1 |
| Blade feedback | BladeMotorV2.GetMeasuredSpeed, GetRunningState and GetErrorStatus, main blade motor 0 |
| Cutter position | LocalPosition.GetCoordinate2DAt, cutting-disc coordinate 1 |
| Native odometry | WheelImuFuse.GetIsReady and GetPose |
| State | MowerApp.GetState and GetActivity |

Wire requests use the existing linked protocol, transaction correlation and
CRC framing. Indexed getter arguments are fixed bytes `00` or `01`, never
caller-supplied. Echoed motor/sensor indices must match. The getter allowlist
rejects speed setters, Start, fault clears, origin setters, authentication and
file/firmware operations. GATT writes carry getter requests and link setup/close;
the capture is not passive packet observation.

The schema resolves signed 16-bit angles and speed correctly. Angles are in
0.1 degrees; local distances are millimetres; wheel/driver speeds are reported
in mm/s; measured blade speed is RPM. Wheel rotation-counter units and native
WheelImuFuse pose scales/reference axes are not established and stay raw.
The IMU reliability field is an unlabelled byte, displayed as a raw flag rather
than silently treated as a calibrated quality score.

## API boundary

- `GET /api/native-telemetry`: selected-mower cache/history only.
- `POST /api/native-telemetry/read`: only `expected_mower_id` and
  `expected_map_sha256`; fixed three-sample capture. Extra properties are refused.
- `GET /api/native-telemetry/export?expected_mower_id=…`: complete selected-mower
  native history. A changed mower selection refuses the export.

The mower and map are checked before and after a capture. A changed selection,
map, serial, version, schema, operation, argument, scalar width, unit or query
ordering prevents import. A failed read retains earlier accepted data.
Disconnected/example workspaces expose no real native samples.

## Map evidence and remaining qualification

Optional sensor observation dots require the existing accepted native map frame,
matching serial, map hash, origin and dock endpoints. Both ends of the pose
bracket must report ready/reliable with positive reported accuracy. A
provisional two-second batch ceiling hides locations from slow captures. The
points are observations only: no interpolation or cutter footprint is drawn.
Other sensor readings remain visible when position is unreliable or unmapped.

The raw sample flags remain observational. The separate stationary survey
and last-cut layers apply their own calibration and evidence checks.

## Historical onboard tilt layer

The Terrain panel also offers **Historical onboard tilt** from authenticated
collector logs. It is a separate purple planning layer, not merged with the
nearby stationary survey. Samples are placed only after the collector origin
matches the verified EPOS frame, the current map registration passes the dock
anchor check, and the reported position is reliable with at most 250 mm error.
Only work-area cells outside stay-out zones are counted. The panel reports the
fraction of 1 m work-area cells with observations. These logs use boot-relative
sample clocks, so upload receipt time is not displayed as the time of mowing.
This layer has no calibrated downhill direction, is not proof of grass being
cut, and does not authorize terrain-based routing. Conflicting readings remain
marked and blank cells remain unknown. A broad scan still requires verified
coverage of the full registered work area.

## Stationary steepness map

On **Terrain & incidents**, use **Capture 3 sensor samples** for each reference.
Save one capture on a level surface, then two on the same independently
measured incline with the chassis facing different directions. Select the
three captures under **Set up calibration** and enter the measured incline
in degrees. The PC stores the reference captures, model and firmware identity
with the selected mower's calibration.

The calculation subtracts the level roll and pitch offsets, takes the norm
of the two tangent components and fits a scale to the known incline. The
second heading must agree within 1.5°. The software accepts reference
angles of 3° to 25° and displays estimates within the calibrated range
plus the reference tolerance. These are initial acceptance limits for
the estimator. Physical checks establish its usable range on this mower.

Each reference and survey capture needs at least three stable stopped
readings, a ready orientation sensor, zero wheel and blade speeds and stable
wheel counters. A mapped survey must be newer than the references and match the current verified EPOS
origin and dock endpoints, and keep both position estimates and their
reported accuracy inside one 1 m cell for every sample. The position error
estimate must be at most 250 mm at both ends of the bracket. A same-origin
map edit can show the same surveyed cells after re-registration.

The map shows the median slope of accepted captures per cell. It distinguishes
single captures, repeated captures, and repeats with a reported heading
difference of at least 60°. A spread over 2° is shown as a conflict. Blank
ground stays unknown. Detour preview can use the repeated slope magnitudes.
[Software and browser verification](verification/stationary-terrain-app-2026-11-10.json)

### Downhill direction

In the steepness calibration, enter the optional **Downhill bearing** measured
clockwise from true north. Use the incline reference with the mower facing
directly downhill. Take the check capture on the same surface a quarter-turn
left, with downhill on the mower's right. Leave the bearing blank for a
steepness-only calibration.

The two incline captures need the current registered EPOS frame and reliable
headings on both sides of each tilt reading. Reported heading accuracy and
spread within each capture must be at most 5°. The check capture must agree
with the reference turn and downhill bearing within 10°. These checks fit the
heading and tilt signs from the references.

Arrows use stopped captures with slopes from 3° through the reference angle.
At least two captures in a cell must span headings 60° apart and agree on the
downhill bearing within 15°. The arrow shows their median bearing with its
observed spread. Cells with weaker evidence can still show steepness. A
same-origin map edit keeps the direction calibration after registration. A
different origin requires new direction references. Physical comparison against
surveyed slopes is pending before the estimates can inform routing.
[Downhill direction verification](verification/terrain-downhill-direction-2026-11-10.json)

## Observed fault episodes

The PC activity recorder groups fresh cloud reports of Trapped (9), Stuck in
charging station (16) and Chassis collision (148) into episodes. Repeated
timestamps keep the same episode. Later fresh reports extend its observed span.
A fresh code change records clearance or replacement when the two status and
receipt clocks are within three minutes. A gap or lost connection leaves the
outcome unknown. A held code after an interruption needs a fresh different code
before it can start a separate episode.

On **Terrain & incidents → Observed fault episodes**, select one type and an
optional UTC date range. The view uses up to 200 saved episodes. It places one
episode in a 2 m cell when a stationary native pair falls within both the
status and receipt span. Both readings and their accuracy bounds must fit
inside that cell on the verified EPOS frame. Conflicting cells and episodes
without a qualified position stay in the table. History shows their observed
span and outcome. The stationary point is a reading taken during the reports.
Exact onset, physical duration and impact location remain unknown.

Open **Compare sampled travel in fault cells** to see each selected cell's
episode count, estimated minimum distance, paired motion readings and observed
entries. The UTC dates apply to both sources. Episodes count once and multiple
episodes in a cell share the same travel total. A cell without qualifying
movement readings displays **No qualifying sample**.

Travel uses the same reliable pose and motion rules as the satellite search
comparison. It can come from a different time than the episodes in that cell.
Same-origin map edits preserve the samples after registration. Changing the
dates or registration hides earlier travel results. The comparison describes
recorded samples and leaves field fault rates unknown.
[Sampled travel at fault cells verification](verification/fault-episode-travel-2026-11-10.json)

The existing fault-report map keeps manufacturer messages and their mower
clock. Long satellite searches have their own layer below. Radar avoidance and
measured field exposure still require qualified data.
[Episode verification](verification/observed-fault-episodes-2026-11-10.json)

## Satellite search map

In **Terrain & incidents**, open **Satellite search map** to see saved cloud
search episodes lasting more than 600 seconds. The list includes unlocated
episodes and lets you filter by the UTC date first observed by the PC.

The app checks that the first vendor status time preceded PC receipt by at
most 180 seconds. It looks for a saved, reliable native position read within
30 seconds before that first vendor report. The read must match the mower and
registered EPOS origin, finish before the report, and have a reported accuracy
of 500 mm or better. The app uses saved sensor captures and the latest
registered nearby read. A same-origin edit keeps the eligible history after
re-registration. A changed origin requires evidence in the new frame.

Each episode can contribute one count to a 2 m cell when the reported accuracy
ring fits entirely within that cell. A ring crossing a cell edge remains
visible as a prior-position marker. The table shows its read time and age.
These are prior readings. The mower's movement after a reading and the exact
outage location remain unknown.
[Software and browser verification](verification/satellite-search-map-2026-11-10.json)

### Recorded travel comparison

In **Satellite search map**, use **Cell layer** to switch between search
counts, recorded travel, and matched searches per 100 m. The table shows
travel, paired readings, observed entries, and matched versus mapped searches
for the selected UTC dates. An entry requires two positions in different cells.

Travel uses reliable positions bracketing one native sample with at most two
seconds between the position reads and corroborating motion feedback. The app
rejects pairs that exceed its 1,500 mm/s plausibility limit. It subtracts the
reported position errors and estimates a minimum distance inside each eligible
cell. Within one cell it also accounts for the possibility of leaving and
returning. Across cells it credits only the minimum travel near the two known
endpoints. Intervening cells, gaps between captures, overlapping pairs already
credited, and pairs crossing a UTC date boundary add no travel.

A search contributes to the per-distance comparison when its prior-position
reading ended a credited travel pair in the same cell and on the same UTC day
as the first PC observation. The comparison uses the selected saved recordings.
Unobserved travel and searches remain unknown. If the episode archive exceeds
the view's 200-episode limit, the table still shows travel and available counts.
The per-distance comparison is withheld. Continuous exposure and measured field
event rates still need validation.
[Software and browser verification](verification/sampled-travel-comparison-2026-11-10.json)

### Detour preview

In **Terrain & incidents**, select a work area in **Detour preview**. Choose
the start and finish on the map, set a route clearance, and select **Compare
routes**. The default clearance is 0.50 m. The dashed line shows the shortest
route found through the work area. The solid line shows an alternative that
also clears the mapped search cells for the dates selected below the map.
The table compares route length and the number of search cells within clearance.

Both routes use the same endpoints, work boundary and stay-out zones. The
planner checks entire segments against the rounded EPOS geometry. It searches
candidate bends from inset boundaries and adds a 2 mm allowance for coordinate
rounding. If no detour is found, the shortest preview remains visible. The
panel reports invalid endpoints and search limits separately. A new map,
clearance or search selection clears the old comparison.

Mapped search cells represent prior position readings. The comparison stays
inside the selected work area. Vehicle turns, slope, travel to charge and
observed field incident rates remain separate qualification steps.
[Software and browser verification](verification/detour-preview-2026-11-10.json)

#### Slope limit

After saving a slope calibration, turn on **Avoid steep measured cells** in
**Detour preview** and enter a limit up to the measured reference angle.
The planner uses cells with repeated or cross-heading observations on the
current registered map. It adds the cell's observed spread, the calibration
check error, and 0.1° for rounding to the median slope estimate. A cell over
the selected limit joins the search cells in the detour's clearance check.

Each route shows the distance inside repeat-surveyed cells and the unknown
distance. Single and conflicting observations, gaps, and travel along a
cell edge count as unknown. When no detour fits both constraints, the table
retains the shortest preview and its nearby cells. A terrain refresh clears
a comparison that used the earlier readings. Physical approach direction,
traction and turn behavior still need field verification.
[Software and browser verification](verification/slope-detour-preview-2026-11-10.json)

#### Climb, descent and side slope

With a current downhill calibration, **Avoid steep measured cells** also shows
the peak estimated climb, descent and side slope along each proposed route.
The calculation projects the calibrated grade onto and across each segment
where it crosses a cell with an agreeing downhill bearing. Reversing a route
swaps its climb and descent estimates.

The table shows distance with a bearing separately from unknown direction.
Unknown includes survey gaps, cells with steepness alone and routes along
cell edges. If a route has no qualifying distance, its angle estimates stay
blank. The clearance check uses the full slope magnitude with its planning
margin. Field trials must verify traction and approach feasibility.
[Directional route verification](verification/detour-directional-slopes-2026-11-10.json)

#### Trapped and collision reports

Turn on **Avoid selected trapped and collision report cells** to include
the on-map reported GPS points selected in **Fault-report heat map**. The
selection uses the fault map's categories and mower-clock dates. The satellite
search map keeps its own dates. Reports in the same 5 m cell share one
clearance check. The table shows report, search and slope counts separately.

Each report cell is a planning area around saved GPS with unknown fix age
and accuracy. A fresh map registration or report filter change clears a
comparison that used different evidence. The shortest preview remains visible
when the selected cells block the alternative. The preview reads saved reports
and needs field verification before it can inform mowing behavior.
[Software and browser verification](verification/detour-fault-reports-2026-11-10.json)

#### Observed episode cells

Turn on **Avoid selected observed episode cells** to add the 2 m stationary
cells from **Observed fault episodes**. The episode type and UTC date filters
choose the cells. Multiple episodes in a cell share one clearance check. The
table counts episode, report, search and steep terrain cells separately.

A cell uses the current map registration and a qualified stationary reading
within the reported episode span. Episodes with missing or conflicting positions
stay in the episode table. Changing the episode filters, refreshing the archive
or changing registration invalidates a comparison that used earlier episode
evidence. When the selected cells block the alternative, the shortest preview
stays available for comparison. Field trials are needed to verify turns and
return to charge.
[Episode detour verification](verification/detour-episode-cells-2026-11-10.json)

## Last-cut history

On **Cutting coverage**, choose an observed straight mowing capture under
**Set up cut calibration**. The reference needs independent measurements of
minimum cut width and the additional cutter-centre error, including sensor lag.
The app checks for distinct, mapped observations with measured blade RPM and
enough precision to place a footprint. The saved calibration also limits
future samples to the tested read span, speed and minimum blade RPM.

The map uses 25 cm tiles with 5 cm squares inside them. The 440 iQ's nominal
width is 24 cm. Each square is credited only when it fits entirely inside
the measured cutter disc after subtracting the position and calibration error.
The recorded time is the PC's blade-speed observation time.
[Husqvarna operator's manual](https://www-static-nw.husqvarna.com/hbd/tdrdownload/v2/pub000104398/doc000255931/OM/vZlpIoyHDh8cAB4Ythlx7ECH3HI?httproute=True)

Blade-off travel, turns outside the calibrated motion range, low-quality
positions and unsampled gaps leave no footprints. The layer uses the cutter
positions in the fixed native capture. The raw Wi-Fi files and onboard upload
records need their own position, blade and timing qualification before they can
feed this layer.

The PC rebuilds the latest timestamps from its saved captures and calibration
history. Each calibration applies from its reference capture forward, so a new
calibration preserves old observations. A same-origin map edit preserves the
history after re-registration. Current work areas and stay-out zones clip the
view. A changed origin hides the earlier frame's footprints.
[Software and browser verification](verification/last-cut-app-2026-11-10.json)

### Compare saved cut coverage

Open **Compare saved cut coverage** on **Cutting coverage**. Each window
includes its start and end dates in UTC. The app rebuilds the footprints for
each window using the calibration in effect when each capture was made.

Window B uses the current work areas and stay-out zones. Window A can use the
same boundaries or a saved revision. A saved revision needs an exact-map
capture that matched its registration when recorded and shares the verified
current EPOS origin. Conflicting saved origins block the comparison.

The comparison shows evidence in either or both windows inside the current
mowing ground. The totals separate earlier footprints inside the current
boundaries from those outside them. Blank ground has no saved evidence in the
chosen windows. Overlapping date windows can include the same observation.
**Inspect coverage evidence** shows each window's qualified square count
before clipping and the latest revision in the calibration history used.

The PC bounds each window to 366 days and reads up to 5,000 saved native
captures, with a combined limit of 250,000 qualified 5 cm squares. **Download
cut comparison** exports clipped layers and areas with the map hashes and date
windows. The geometry uses local east/north millimetres.
[Comparison verification](verification/coverage-comparison-2026-11-10.json)

### Resume priority preview

In **Cutting coverage**, select a work area under **Resume priority preview**.
The preview ranks blocks by their oldest saved cut and protects cuts from the
last 24 hours by default. Change the window from 1 to 720 hours. Ground with
no saved record has its own optional layer and ranks after dated targets.
The recent, older and unknown area totals describe the saved evidence.

The preview groups targets into 2–16 m blocks, clips them to the current work
area and subtracts stay-out zones. A refreshed history or changed map clears
the preview. After a same-origin edit and registration, generate a new preview
to keep the history for overlapping ground and show added ground as unknown.
Each target can be focused on the map. The order is for review in the app.
Onboard resume and field verification remain open.
[Software and browser verification](verification/resume-priority-app-2026-11-10.json)

After generating priorities for a registered area with older recorded cuts,
open **Resume pattern comparison** on the same screen. Choose a distance from
1 to 500 m and select **Preview resume patterns**. Both patterns start at the
beginning of their first fitted run. The model stops at the chosen distance or
the end of that run, including any fitted turn or link travel. The table shows
the area and share of older ground reached. Ground with no saved record has a
separate row when included in the priorities.

The map shades the modeled early cut and draws the full fitted routes for
context. Refreshing the last-cut map or changing the work area clears the
comparison. Coverage and positions must agree on the current registration.
Routing to the start and measuring actual mowing time need field checks.
[Resume pattern verification](verification/resume-pattern-comparison-2026-11-10.json)

Enable **Compare alternative starts** before generating the preview to score
up to 12 fitted starts per pattern. The scan considers the start of each run
first and then entries after fitted links and turns. Each candidate uses the
remaining portion of its own run and the same travel limit. The highest score
is the largest area of older recorded grass reached. Equal scores keep the
earlier entry in the scan. The table reports how many starts were checked and
keeps the first-run figures for comparison.

Use **Pattern map overlay** to switch to the highest-scoring start. The dot
marks the chosen run and pass and the shading shows its early modeled cut.
[Start ranking verification](verification/resume-start-ranking-2026-11-10.json)

Under **Travel to resume starts**, pick one point in the selected area and
select **Preview approach distances**. The solver uses the same clearance as
the fitted pattern and checks the work boundary and stay-out zones along each
approach. The table shows travel to each start and total travel with the
modeled run segment. Missing, blocked and low-clearance starts stay visible.
The dashed line follows the selected **Pattern map overlay**. Changing the
point, pattern inputs or registered coverage clears the distances and route.
[Approach verification](verification/resume-approach-2026-11-10.json)

**Forward fit** rounds the approach at the selected minimum turn radius and
tries a bounded set of lead-ins aligned with the fitted pass. It checks each
straight leg and arc against the same clearance and matches the final tangent
to the pass. A solid line shows a fit when found. The map distance stays in
its own column if the bounded check finds no fit or reaches its limit. At a
coincident origin and pass start, the distance is zero and heading still
needs checking. The preview assumes the mower can face the first approach leg.
Actual starting heading and turn response need field checks.
[Forward fit verification](verification/resume-forward-fit-2026-11-10.json)

Enter a **Total travel limit** and select **Compare within total travel** to
include the fitted approach in that distance. With alternative starts enabled,
the same checked entries are scored again. With it off, only the first entry of
each pattern is checked. The model subtracts fitted approach travel first, then
scores older grass reached within the remaining part of that run. A start can
use the full limit and leave zero travel for mowing.

The table separates starts with no forward fit, over-limit starts and checks
that hit the calculation limit. **Pattern map overlay** can show the top
checked approach and the cut within the total limit. Changing the limit clears
this result and keeps the separate approach distances available.
[Total travel verification](verification/resume-total-travel-2026-11-10.json)

## Dead reckoning replay

In **Terrain & incidents**, select a work area and choose a route start in
**Detour preview**. In **Dead reckoning replay**, set a clockwise heading
from north, signed wheel speeds, a trace duration, and the assumed clear
radius around the start. The overlay shows the estimated route, position
uncertainty, and the stopping envelope at the last accepted point.

The synthetic profile uses a 400 mm wheel track, a 450 mm footprint radius,
30 mm initial position error, and 2° initial heading error. Its braking
assumptions are a 250 ms response time and 500 mm/s² deceleration. The model
adds wheel speed error, slip allowance, and heading drift as time and travel
increase. The replay checks the full curved sweep against the work boundary,
stay-out zones, and the assumed clear radius. It stops at the first clearance,
uncertainty, distance, time, or motion evidence limit.

The estimator checks an ending position and heading against the replay
envelope. The two poses stay separate.
[Software and browser verification](verification/dead-reckoning-replay-2026-11-10.json)

### Replay a saved motion window

Select **Saved capture window** under **Motion source**. Choose the work area
containing the saved window and set the assumed clear radius. The app uses the
saved starting pose and takes its heading from the current same-origin
downhill calibration. After the interval completes, the purple marker shows
the saved ending pose. The app compares it with the estimate at that time.

The view shows up to 50 qualifying windows from the latest 50 native captures.
Each window uses a single sample with two reliable poses and recorded driver
and wheel speeds. Pose receipts must be at most 500 ms apart, the speed reads
must fit within 100 ms inside that bracket, and the sample's receipt duration
must agree with its monotonic duration within 20 ms. Earlier captures than the
heading references and captures for another frame or firmware are excluded.

The model holds the recorded speeds constant over the receipt window and
assumes positive speeds mean forward motion. The 400 mm wheel track and braking
profile are the same assumptions as in simulation. Separate Bluetooth samples
retain their gaps and start from their own recorded poses. Physical checks
still need to establish wheel polarity, actual acquisition timing, slip and
braking before terrain correction or onboard use.
[Saved motion replay verification](verification/saved-motion-replay-2026-11-10.json)

### Check wheel signs and turns

In saved capture mode, open **Check wheel signs and turns**. The selected
window compares travel and turn directions inferred from the saved poses
with the wheel readings as reported. The archive table compares the four
choices for inverting wheel signs and lists agreements, conflicts and
unclear windows separately for travel and turns.

Travel projects the displacement onto the midpoint heading and requires the
result to exceed both position errors and the heading projection margin.
Turns require a heading change beyond the two heading errors. Near-zero
wheel evidence and turns outside the 90° comparison range remain unclear.
The archive excludes overlapping receipt windows. These are sign checks
against the selected recordings. Actual wheel geometry, timing, slip and
independent field checks still determine model qualification.
[Wheel direction verification](verification/wheel-direction-check-2026-11-10.json)

The November 10 owner archive check found zero accepted native sensor captures
and one saved collector entry with five tilt and clock samples. A recorded
motion replay needs paired wheel speeds, a qualified heading reference and
sensor timing from the same run. The saved entry supports reviewing stationary
tilt and native clock intervals.

## Remaining physical qualification

1. Confirm successful stopped-state reads, units, timing and plausible zero
   wheel/blade feedback against the physical mower.
2. Verify the app's level and independently measured incline calibration on
   the mower. Establish heading reference and test dynamic acceleration and
   turn effects before using moving captures.
3. Measure sample cadence and sensor lag during a bounded normal movement trial;
   compare wheel increments/speeds with independent travel and turning distances.
4. Validate cutter-centre position, physical cut width, blade-running feedback
   and position error against an observed short cut. Verify the software's
   sampled footprints and timing limits on the actual mower.
5. Qualify wider-range transport or onboard buffering if PC Bluetooth cannot
   cover the lawn; nearby captures alone do not establish whole-lawn recording.

The [feature roadmap](440IQ_FEATURE_ROADMAP.md) records the remaining
dead-reckoning and concentric contour field trials and onboard work.
