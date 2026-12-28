"""Generate the human feature list from the same catalogue used in the app."""
import json
from pathlib import Path
import sys

root = Path(__file__).resolve().parents[1]
catalogue = json.loads((root / 'feature-catalogue.json').read_text(encoding='utf-8'))
stages = {'ready': 'Available in this starter', 'planned': 'Planned', 'research': 'Needs protocol/firmware research'}
routes = {'app': 'App', 'cloud': 'Cloud', 'local': 'Local bridge', 'cloud-local': 'Cloud/local bridge', 'firmware': 'Firmware'}
lines = [
    '# RoboMower app: complete screen feature list', '',
    'Updated December 28, 2026. Platform: responsive React/TypeScript progressive web app,',
    'with a Python/FastAPI service and SQLite observation storage on the PC.',
    'Windows is the first target; the same interface adapts to Android.', '',
    'This is the target inventory for the 440 iQ, including capability-dependent',
    'Automower Connect functions and the requested upgrades. It is not a claim of',
    'complete vendor-app parity today. Individual mower/firmware support must be',
    'checked, and unsupported options should be explained or hidden.', '',
    'For actual completion and missing owner/field tests, use the',
    '[November 19 completion review](440IQ_FEATURE_ROADMAP.md#completion-review-and-stopping-point-november-19).',
    'Implementation stages below are not end-to-end acceptance results.', '',
    '**Available** means implemented in this starter. Owner cloud connection and',
    'display of actual cached areas/schedules are verified; continuous live',
    'recording is not yet qualified. Fixed public Bluetooth location reads and',
    'registered mower/station markers are verified on the owner Main 112.3 mower.',
    'General Bluetooth control, mower Wi-Fi configuration, map editing, driving',
    'remain incomplete. Fixed firmware job and file-delivery controls are software-qualified,',
    'with owner execution pending. Fixed cloud controls have contract and browser coverage;',
    'hardware outcomes are recorded per capability. See [control boundaries](440IQ_APP_CONTROLS.md).', '',
    'The app runs on this PC at `http://127.0.0.1:8321`. Opt-in phone access uses',
    'authenticated HTTPS over a private network while the PC service runs.',
    'See [phone setup](../app/README.md#phone-access). Android installation and',
    'field connectivity still need device tests.', '',
    'The example lawn and heat maps are synthetic previews, never real coverage',
    'or sensor evidence. The recorder stores received observations, preserves',
    'source timestamps and keeps sample/real-mower histories separate.', '',
    'Overview combines the EPOS map, object controls and saved layers.',
    'Its object list enables/disables supported work areas and synchronized zones.',
    'The owner cloud currently returns no controllable zones; those boxes stay unavailable.',
    'Path editing and a cutting trace remain unavailable. Maintenance-point parking uses',
    'the normal vendor-app cloud route; physical arrival is not independently verified.',
    'Planning, calibration and map revisions are retained under Map tools.',
    'It does not substitute the example lawn if download fails. Nearby position',
    'overlays show source, age and reported accuracy, with timestamped GPS fallback',
    'when RTK is unreliable. See [location protocol and limits](440IQ_MAP_LOCATION_READ.md).', '',
    'The app also keeps a PC-local alert inbox, observed event/job history and',
    'display/notification preferences. Desktop notifications default off and need',
    'browser permission. Gaps and unknown job starts remain explicit. See',
    '[events, alerts and preferences](440IQ_APP_ACTIVITY.md).', '',
    'The Firmware screen reads Main/package versions and board inventory through',
    'fixed public Bluetooth operations. Historical research image verification',
    'is shown separately; the current flash image hash is not measured. See',
    '[firmware inventory](440IQ_APP_FIRMWARE.md).', '',
    'Mower & maintenance includes a fixed public battery/sensor health read.',
    'Charge, health and battery-life fields remain separate, with signed current',
    'and native temperature scaling preserved. See [health report](440IQ_APP_HEALTH.md).', '',
    'Nearby mowing and accessory settings have a public snapshot, with reported',
    'availability and unknown enum codes kept explicit. Seven PC edits include',
    'lighting, timer, ECO, mower house and spot sensitivity, with preflight/readback',
    'and optional Windows-encrypted owner PIN. Owner spot write/restore passed;',
    'actual operator execution, other controls and mowing effects remain pending. See',
    '[settings protocol](440IQ_NATIVE_SETTINGS.md).', '',
]
for screen in catalogue['screens']:
    lines += ['## ' + screen['title'], '', screen['description'], '',
              '| Feature | Behavior | Stage | Access |', '| --- | --- | --- | --- |']
    for f in screen['features']:
        name = f['title'] + (' (upgrade)' if f['kind'] == 'upgrade' else '')
        stage = f.get('stage_detail', stages[f['stage']])
        if f.get('doc'):
            name = f"[{name}]({f['doc']})"
        if f.get('details_doc'):
            stage += f" [Details]({f['details_doc']})"
        route = f.get('route_detail', routes[f['route']])
        lines.append(f"| {name} | {f['description']} | {stage} | {route} |")
    lines += ['']
lines += [
    '## Implementation and validation order', '',
    '1. Accept the first read-only PC session and recorder using the owner account.',
    '2. Qualify local telemetry, actual map loading, cloud controls and schedules.',
    '3. Implement cleared-fault acknowledgement and selected recovery policies.',
    '4. Add incident and terrain observations, maps and measured route trials.',
    '5. Add verified cutting history and progress that survives area edits.',
    '6. Qualify mowable paths and additional onboard planner behavior.', '',
    'Only a matched, separately qualified installer/restore may deploy a new',
    'firmware behavior. The existing fixed-sector diagnostic route does not',
    'establish arbitrary-image or interrupted-write recovery.', '',
    '## Sources and scope', '',
    '- Existing [cloud client and reference provenance](../connect/README.md).',
    '- Captured Main 112.3 metadata, Android screen investigation and',
    '  [manual-action catalogue](440IQ_MANUAL_ACTION_AND_RECOVERY.md).',
    '- [Owner improvement requirements](440IQ_FEATURE_ROADMAP.md).',
    '- [Official 410/420/440 iQ operator manual](https://content.tdr.dss.husqvarnagroup.net/pub000104398/doc000258616),',
    '  sections 3 and 5; used to cross-check operation/accessory/security/setup categories.',
    '- [React application guidance](https://react.dev/learn/build-a-react-app-from-scratch),',
    '  [PWA installation](https://web.dev/learn/pwa/installation) and',
    '  [secure-context requirements](https://developer.mozilla.org/en-US/docs/Web/Progressive_web_apps/Guides/Making_PWAs_installable).', '',
    'Single source: `app/feature-catalogue.json`; regenerate this document with',
    '`python app/scripts/feature-docs.py`. Use `--check` to detect drift.', '',
]
text = '\n'.join(lines)
target = root.parent / 'docs' / '440IQ_APP_FEATURES.md'
if '--check' in sys.argv:
    if not target.exists() or target.read_text(encoding='utf-8') != text:
        raise SystemExit('Feature document differs from the app catalogue. Regenerate it.')
else:
    target.write_text(text, encoding='utf-8')
print(f"{len(catalogue['screens'])} screens, {sum(len(s['features']) for s in catalogue['screens'])} features; document matches catalogue.")
