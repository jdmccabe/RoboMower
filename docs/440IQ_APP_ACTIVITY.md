# Events, alerts and saved preferences

November 3, 2026. The companion has a persistent event timeline and alert inbox,
observed mowing history, and PC-local display/notification preferences.
See [verification](verification/app-activity-2026-11-03.json).

## Screens

- **Overview:** recent alerts and a link to the full inbox.
- **History & diagnostics:** events and app commands, filters, search, mark-read,
  latest-event export and observed mowing windows. Mower-clock message history
  remains separate because its clock has no supplied timezone.
- **Top bar:** unread alert count, linking to history.
- **Settings & security:** metric/imperial distances, 12/24-hour time, selected or
  browser timezone, interface size, reduced motion, alert categories, desktop
  notification permission and quiet hours. Preferences persist in this PC's
  SQLite database. English is the current interface language.

The display timezone changes PC observation timestamps. It does not reinterpret
the mower's local schedule or message clock. Changing units does not change
stored coordinates, cutting height or any mower setting. A stale preference
draft is rejected if another window saved first; Reload saved preferences
discards the draft and loads the accepted values.

## Observation rules

Events are derived only from successful explicit cloud reads or the existing
recorder. Opening a timeline polls the local database, not Husqvarna. The
recorder remains opt-in; it is not enabled by this feature.

The first observation establishes a baseline and generates no alert or claimed
job start. A persistent cursor per source/mower prevents duplicate events across
reads, browser reloads and service restarts. Out-of-order observations cannot
rewind the cursor. Demo and cloud records remain separate.

Reported state/activity, work-area changes, faults, fault clears, online/offline,
charging, waiting-to-update state and area progress reaching 100% produce
different event types. A repeated fault is not counted as another incident.
Reported progress is not independently verified cutter coverage. Waiting to
update is not a claim that a new package is available.

More than 180 seconds between observations creates a gap. Changes across it
remain visible with uncertain timing; they cannot establish area completion or
continuous mowing. An observed mowing window ends at a gap or a reported stop,
charging break or area switch. A baseline already mowing has an unknown start.
These windows are not exact run times or proof of completed work.

A prolonged satellite-search alert requires the cloud explicitly reporting
`SEARCHING_FOR_SATELLITES` while the mower is online. Distinct vendor status
timestamps must span **more than 600 seconds**. A gap over 180 seconds between
those timestamps or between the PC's first reads of them ends the window.
Repeated reads of the same status add zero elapsed time. Missing timestamps,
offline reports and leaving the search state also end the window.
Use **Satellite search** in the History event filter to review these reports.
Each new episode keeps one alert at the time it first exceeds ten minutes.
The same row tracks the span through the last fresh search report. A fresh
status change within both time limits records that the search status cleared.
An interrupted observation records an unknown outcome. The PC records when
it observed those changes. The exact outage onset, recovery and location
remain unknown. Earlier alerts retain the duration captured at creation.
[Software and browser verification](verification/satellite-search-episodes-2026-11-10.json)

Terrain & incidents can associate an episode with an eligible saved position
from before its first report. [Satellite search map](440IQ_NATIVE_TELEMETRY.md#satellite-search-map)

The event view/export is bounded to 200 recent events and 200 app commands.
Unread count covers all saved events. Job history uses the latest 2,000 events
and reports truncation. Older raw recordings are still available through the
complete observation export. Historical recordings are not silently replayed
into newly dated events. External firmware tools do not feed this timeline yet.

## Recommended mowing time

Open **Schedule & jobs → Edit recurring schedule → Recommended mowing time**.
The preview reads the PC's saved observations and map. An irregular 440 iQ
estimate scales the model's 24-hour daily operating allowance by the fraction of
its rated 1-acre work area. The app can measure a uniquely matched work-area
polygon in the registered map after subtracting stay-out zones. You can also
enter the measured area or the operating minutes you measured.
[440 iQ specifications](https://www.husqvarna.com/us/robotic-lawn-mowers/automower-440-iq/?article=970727601)
[Capacity guidance](https://www.husqvarna.com/us/support/articles/understanding-the-work-area-capacity-and-maximum-cutting-time-of-your-automower-robotic-lawn-mower-ka-01508/)

A systematic estimate extrapolates a full pass from saved reports for the same
area and reported settings. It needs at least three distinct mowing intervals,
ten minutes of observed mowing and five percentage points of reported progress
within the last 100 saved observations and 14 days. It excludes intervals that
cross a stop, a change of area or a gap over three minutes. It adds a charging
allowance from the model's published typical mow and charge times. If reports
are sparse, enter a measured full pass including travel and charging. The
weekly estimate uses full passes. A separate number estimates the time left in
the latest reported pass. Conditions on the lawn can change both estimates.

Choose days and hours in the mower's local clock. The preview keeps existing
draft windows, accounts for saved windows in other areas and shows any
remaining shortfall. **Add suggested windows to draft** fills the local editor.
Review the windows there and use **Save schedule to mower** to apply them.
[Verification](verification/mowing-time-2026-11-10.json)

## Notifications

The inbox is always available. Desktop notifications default **off**, require
an explicit browser permission action, and need the app open. They do not enable
the recorder. Existing inbox items do not generate desktop notifications when a
window opens. New eligible notices are claimed once in SQLite across windows;
a browser/OS delivery failure leaves the inbox item intact but is not retried.

Category switches and quiet hours affect desktop delivery, not event retention.
Quiet hours use the selected display timezone, including its daylight-saving
rules. An overnight interval wraps midnight; the end time is exclusive. Equal
start/end times mean quiet all day. Suppressed notices are not replayed in a
burst when quiet hours end. The inbox is the durable record, not OS delivery.

Mark read changes only the selected source/mower's shown notices. It never
acknowledges a mower fault or starts/resumes mowing. All new endpoints are
PC-local data operations:

| Endpoint | Effect |
| --- | --- |
| `GET/POST /api/preferences` | Read/save validated values with expected revision |
| `GET /api/activity` | Selected source/mower's event cache and app command outcomes |
| `POST /api/activity/read` | Mark specified selected-workspace notices read |
| `POST /api/activity/claim-desktop` | Claim specified selected-workspace notice IDs once |
| `GET /api/activity/export` | Download the bounded selected-workspace event view |
| `GET /api/jobs` | Derive observed mowing windows without contacting the mower |

Activity and preference data are included in installation reference backups;
cached nearby locations are also included for a cloud mower. The archive retains
its 32 MiB bound and hashes. It is a reference export, not an automatic restore
package. Credentials and firmware remain excluded.

## Acceptance and remaining limits

Synthetic tests cover restart deduplication, offline/gap timer resets, uncertain
jobs, area switches, preference conflicts, shown-only mark-read, cross-workspace
backups, quiet hours, notification claims and responsive layout at 130% size.
The owner account reconnected after service restart. Its real baseline and
preference screens rendered on desktop and phone-size views without exceptions
or overflow. No preference or mower command was sent in that owner check.

Real fault/charging/completion notifications have not been deliberately induced.
OS notification delivery and Android access are unverified; browser notification
tests use a fake Notification implementation. Native fault-clear requirements,
recovery policies and the intermittent Start defect are unchanged.
