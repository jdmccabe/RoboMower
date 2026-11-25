# Cloud mower controls

November 2, 2026, America/Chicago. Overview provides timed mowing, resume
schedule, timed mowing in a selected work area, pause, timed parking, park until
the next schedule and park until further notice. Recovery separately provides
error acknowledgement when the mower advertises a currently confirmable error.

These controls use the official cloud API. They do not modify firmware or
remove native start requirements. A stopped mower may still refuse to start.
The UI explains whether a command was accepted, rejected, not sent, or has an
unknown outcome. Check status reads another cloud observation without sending
the command again. Matching reported status is not a physical execution test.

## Submission and persistence

`POST /api/commands` accepts a request ID, a fixed operation name, the expected
selected mower ID and validated parameters. The ID is a guard against a changed
selection; it cannot select another target. The client cannot supply a cloud
URL, HTTP method or native RPC. A fresh account-selected mower read precedes
each new submission.
Area start requires an existing area and advertised work-area support.
Acknowledgement includes the error code shown to the user; the fresh code and
both confirmation flags must still match. It never also sends Start.

Each request ID is persisted before submission in the private SQLite database.
Reusing the ID returns the existing result, including after a service restart.
Changing its mower, operation or parameters is rejected. A network failure
during submission is marked uncertain and never automatically retried. An
interrupted pending operation is also retained rather than replayed.

`POST /api/commands/{id}/verify` reads status only. The latest results are shown
on Overview and Recovery, with selected-mower separation. Full before-state
observations stay in the local database rather than repeating in every UI poll.
Browser API/command responses are not cached or queued offline.

## Park status

The Park result separates the API response, the travel report and the charger
report. A `FORCE_PARK` override shows that the planner reports parking. A
`GOING_HOME` activity shows travel in progress. A connected, fresh `CHARGING`
or `PARKED_IN_CS` report shows the mower at the charger. A return to Stopped
before either charger activity leaves arrival unconfirmed.

The verifier requires a cloud timestamp later than the preflight receipt and
any previous fresh report. It accepts reports up to three minutes old and
allows a timestamp up to one second ahead of the PC receipt. Cached, offline
and unknown results retain the last fresh report and its check time. Older
saved Park results can be checked again from the command card.

Refresh and the active recorder reuse their existing status reads to update the
latest Park request for three minutes after preflight while awaiting a charger
report. Check status can read another report after that window. Both paths
leave command submission separate. Verify physical arrival separately.

## Verification

### Temporary schedule exceptions

November 10, 2026. **Schedule & jobs → Temporary schedule exception** provides
an immediate parking hold with an explicit policy. Choose Event, Maintenance,
Weather or Other, then select an end or review time in the browser's time zone.
Review the selected mower, policy and time before applying.

- **Timed** uses the vendor's `Park` action. The server converts the chosen UTC
  deadline into whole minutes after a fresh mower read, rounding up. The mower
  returns to its saved schedule after the timer. The UI shows the requested end
  and an approximate timer end based on the API response time.
- **Manual** uses `ParkUntilFurtherNotice`. The review time stays visible in
  the app. Use **Mow → Resume schedule** in **One-off mowing or parking** when
  ready to release the hold.

The provider supports one immediate schedule override. A fresh connected
report must show main-area mode and the normal schedule planner
before this feature submits a hold. An existing override, external restriction
or firmware-update restriction needs review first. The input rejects local
clock minutes that are skipped or repeated by daylight-saving changes.
The request uses the existing command validation, single-submission and
status-check flow.
[Official API](https://docs.developer.husqvarnagroup.cloud/automower-connect-api/swagger.yml)
[Parking guidance](https://www.husqvarna.com/ca-en/support/articles/automower-robotic-lawn-mower-not-following-scheduled-cutting-times-ka-01506/)

The public API specification was fetched again on November 10. It matches
the November 3 reference hash below. The new private reference is
`app/private/reference/automower-openapi-20261110.yml`.

The last possibly submitted exception is retained independently of the latest
20 command cards. Its reason and policy stay in the PC's private command
record. A database claim checks the reviewed previous exception atomically,
including when two clients submit at once. A fresh report is required to check
the previous request before another hold. An uncertain submission remains
available for status checks.

The panel separates API acceptance, the requested time and the newer reported
planner or park mode. A passed end time alone leaves the result awaiting a
fresh report. The existing recorder and Refresh reads can supply that report.
**Check exception status** reads the mower once. The provider owns the timer,
so the PC can be closed after a timed request is accepted. A manual hold
continues past its review time until released.

These exception controls apply immediately. Browser and service verification
used synthetic accounts. Physical parking and timer-based mowing resumption
remain unverified.
[Verification](verification/schedule-exceptions-2026-11-10.json)

### Future parking events

Open **Schedule & jobs → Schedule parking for a future event**. Choose the
reason, start and end or review time, and both policies. Review the mower and
times, then select **Schedule event**. Times are entered in the browser's
time zone and stored as UTC. The start can be up to 366 days ahead. The event
window can be up to 65,000 minutes. Cancel an upcoming event from the same list.

The PC service checks events while it is running and connected to the account.
The browser can be closed and the recorder can stay off. The event targets
the mower saved at review even if a different mower is selected in the app.
Overlapping upcoming events for one mower are rejected. Different mowers can
have events at the same time.

- **Skip after one minute** skips the event when the service checks it more
  than one minute after its start.
- **Start while the event is open** allows a late start before the chosen end.
  Timed parking uses the remaining time. A manual hold uses the end as a
  review time and waits for **Resume schedule**.

An ended window is skipped. A fresh mower read and the existing planner checks
still apply. An offline mower or conflicting hold can leave the event with a
saved **Not sent** outcome. The service reserves the command and marks the
event as claimed in one database transaction. Cancellation can win before
that claim. After a restart, pending events follow the selected missed-start
policy. Interrupted submissions retain their outcome for inspection.

Event history shows the API response and any newer mower report. **Check event
status** reads the current report. The service sends at most one parking
request per event. The tests used an isolated database and simulated account.
Physical parking and return to schedule still need field verification.
[Verification](verification/scheduled-events-2026-11-10.json)

### Automation activity and pause

Open **Automations** to see the selected mower's scheduled parking outcomes.
The activity log shows the event window, the reason it was processed or
skipped, the command response and any mower report. Schedule review shows
overlapping windows. The activity log also flags a queued manual hold that
could block a later event.

**Pause automations** saves a setting for this PC across accounts and service
restarts. The switch is available while disconnected. Paused events wait in
the queue and follow their missed-start policies when resumed.

The worker checks the setting when claiming an event and when reserving its
submission after preflight. An interrupted preflight records **Not sent**.
Use the event status to inspect a request that has already started submitting.
**Resume automations** checks the latest setting before enabling the worker.
[Verification](verification/automation-activity-2026-11-10.json)

### Rain and frost rules

Open **Automations → Rain and frost rules** for the selected mower. Enter a
forecast point with up to two decimal places, choose rain and frost thresholds,
and set a drying time. **Check forecast** previews the current hour and the
proposed hold. To let the PC schedule parking, select **Enable automatic
parking** and save. The rule starts disabled.

The PC checks enabled rules every 15 minutes while the service is running and
connected to your mower account. Forecast requests send only your approximate
forecast point and the forecast parameters to Open-Meteo. The check adds the
hourly rain and showers and compares the colder end of the forecast hour with
your frost threshold. A timed hold ends at the end of the hour, plus the
drying time when rain triggered it. The free forecast API is for personal,
non-commercial use. [Open-Meteo documentation](https://open-meteo.com/en/docs)
[Open-Meteo terms](https://open-meteo.com/en/terms)

**Automation activity** records the forecast reason and command outcome.
Existing scheduled events have priority. A cancelled weather event stays
cancelled for that forecast hour. Disabling the rule or pausing automations
prevents further submissions. Use the mower's normal controls to override an
already accepted hold. An unknown submission stops later holds for that rule
until you review the outcome and save the rule again. Verification covered a
public forecast sample and a simulated mower account. Field parking and
return to schedule still need verification.
[Verification](verification/weather-rules-2026-11-10.json)

### Growth adjustment

Open **Schedule & jobs → Growth adjustment** for a work area. Set up its
peak-growth windows in the draft. Choose cool- or warm-season grass, a minimum
window duration as a percentage of peak, and an approximate forecast point.
**Save growth profile** keeps the peak schedule and settings for this area on
the PC. The rain and frost forecast point, if saved, is offered as a starting
point. Edit the settings or select **Replace peak schedule with current draft**
to change the reference itself.

**Preview growth adjustment** uses seven forecast daily mean air temperatures
starting with the current UTC day. The PC averages the PACE Turf daily growth
index and uses the greater of that percentage and your minimum. It scales the
saved peak durations, preserving start times and weekdays. A zero-percent
result disables all windows in this scope. Temperature is one growth input.
Moisture, light and soil conditions also affect the lawn.
[PACE Turf growth potential](https://paceturf.org/guidelines/growth-potential/)
[UMass Extension mowing guidance](https://www.umass.edu/agriculture-food-environment/turf/best-management-practices-bmps-for-lawn-landscape-turf/8-mowing)
[Open-Meteo forecast documentation](https://open-meteo.com/en/docs)

Review the proposed windows and select **Use adjustment in schedule draft**.
**Save schedule to mower** replaces the recurring calendar for the selected
scope and checks that the cloud calendar still matches the loaded version.
Review it again when conditions change. Each forecast uses the saved peak
schedule, and **Restore peak schedule in draft** brings those windows back
for review. Tests used a public forecast sample and a simulated mower account.
[Verification](verification/growth-rules-2026-11-10.json)

The 440 iQ's built-in Weather Timer is under **Settings → Operation** in
Automower Connect. The public API exposes calendar updates, while management
of the built-in timer stays in Automower Connect.
[Weather Timer guide](https://us-support.husqvarna.com/en/automower/KA-70061)
[Public API specification](https://docs.developer.husqvarnagroup.cloud/automower-connect-api/swagger.yml)

### Mowing profiles

Open **Mower & maintenance → Mowing profiles** to see the profiles Husqvarna reports
and the current profile. If the connected mower reports another available
profile, select it and choose **Review profile change**. The review names both
profiles. Activating loads the selected installation's work areas, map and
settings. The list contains the profile names and active flags, so review the
loaded installation after the switch. [Husqvarna profile guide](https://www.husqvarna.com/uk/support/using-a-husqvarna-automower-robotic-lawn-mower-at-multiple-locations-ka-01309/)
[Public API specification](https://docs.developer.husqvarnagroup.cloud/automower-connect-api/swagger.yml)

**Activate profile** checks the connected mower and the reviewed profile list
again, then sends one request. **Check profile status** reads the current
profile. API acceptance and a reported current profile are separate from the
installation finishing its load.

After a switch requested from this app, download the map in **Lawn & paths**.
The app checks that Husqvarna reports the same current profile before and
after the export. Prior exports stay in **Map revisions**. Reload schedules
and work-area settings for the selected installation. The app checks the
installation and the loaded settings before applying edits. Review the PC's
growth profiles and forecast point if the mower is moving to another site.

Use **Copy current profile** to make an inactive copy with a new name.
**Rename current profile** changes the name of the active profile. **Delete
an inactive profile** removes the selected profile and the installation settings
saved under it. Review the effect before confirming. Names shared by multiple
profiles include the profile ID in the picker. [Husqvarna profile guide](https://www.husqvarna.com/uk/support/articles/understanding-profiles-in-automower-installations-ka-70278/)
[Public API specification](https://docs.developer.husqvarnagroup.cloud/automower-connect-api/swagger.yml)

For edits, the PC rechecks the reviewed list and current profile before sending
one request. The status check reads the new list and reports whether it shows
the requested change. If a create response is lost, the PC looks for a unique
new inactive profile that matches the requested name. An ambiguous result
requires reviewing the list before sending another request.

The saved 440 iQ report contained one active profile. Simulated accounts
verified the switch and edit flows. Live owner profile changes remain untested.
[Activation verification](verification/mowing-profiles-2026-11-10.json)
[Profile edit verification](verification/profile-management-2026-11-10.json)

### Existing controls

Fixed payloads, fresh capability/error checks, wrong-mower response rejection,
uncertain submissions, duplicate protection across restart and HTTP boundaries
passed with a fake cloud transport. Browser checks covered timed area selection,
acceptance feedback, status verification, phone-size pause and error-code-bound
acknowledgement using isolated synthetic routes. No real mower action was sent
during this implementation. Owner execution tests remain unrun.
The [Park verification](verification/park-status-2026-11-10.json) covers travel,
charger arrival reports, the archived return to Stopped and cached status.

The current official specification was fetched November 3 UTC from
[Husqvarna](https://docs.developer.husqvarnagroup.cloud/automower-connect-api/swagger.yml),
SHA-256 `401ad1a3cefadadf934403d349388e3e0b5c7283e132eb5bbb9594ff0cf28043`.
The private reference copy is `app/private/reference/automower-openapi-20261103.yml`.
Its changes from the September reference add an external-reason removal route
and clarify LONA global height. The controls above retain the documented
actions and acknowledgement payloads. The new route is not automatically used.

## Blade-use counter

November 3, 2026. Mower & maintenance provides the fixed public blade-use
counter reset. See [counter contract and qualification](440IQ_APP_BLADE_COUNTER.md).
Owner reset remains unrun; implementation tests used a synthetic transport.
