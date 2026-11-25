# Schedule and supported cloud settings

Schedule & jobs now edits recurring windows for a selected work area, or the
global schedule on a mower without work-area support. Add, copy, disable and
remove windows; overnight duration is retained. Time fields are minutes on the
mower's local clock, without conversion through the PC's timezone.

Saving replaces all windows in that scope. It never sends another area's tasks
to a global replacement route. The app loads the detailed area calendar,
retains a canonical fingerprint and rereads it immediately before submission.
A changed fingerprint refuses the save and asks the user to reload. Unknown
schedule fields are not silently stripped into an incomplete replacement.
The app bounds each scope to 64 windows; this is an editor bound, not an asserted
vendor maximum. Disabling a window clears its weekdays while retaining its time.

Lawn & paths and Mower & maintenance edit reported per-area name, enable state,
cutting height percentage, base direction and direction rotation. Only changed
fields are submitted. Their previous reported values are checked against a fresh
area read, so changing progress does not falsely invalidate an unrelated edit.
Native `enable` writes are matched against reported `enabled` values.
Direction values use tenths of a degree in the protocol and degrees in the UI.
Pattern switching, overlap and gradual height adjustment remain nearby work.

Mower & maintenance also edits advertised headlight modes. Legacy global height
levels 1–9 are exposed only for a mower without work areas and with a reported
global height. The 440 iQ uses per-area percentage height. No unverified
millimetre height is displayed. Current values are checked before either save.

All writes use the fixed, durable [command path](440IQ_APP_CONTROLS.md), including
selected-mower guards, single submission and explicit uncertain outcomes.
Acceptance is separate from the later cloud report. Refresh after saving to
load the reported settings; changing scope or refreshing discards an unsaved
local draft. No firmware write or native interlock change is involved.

The owner account's three detailed area schedules and actual area/headlight
settings loaded and rendered correctly. Unchanged save buttons were disabled.
Synthetic write tests covered payloads, scope, malformed fields, stale-calendar
rejection, partial-area conflicts and model-specific height routing. Browser
save workflows passed with simulated responses. No actual owner write was sent;
physical application remains unrun. See [verification](verification/app-editors-2026-11-02.json).
