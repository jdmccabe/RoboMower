"""One new normal-restart control requiring the owner's saved PIN-off policy.

No setting write or firmware operation; use fresh claims and the qualified
physical reconnection observer. Historical startup controls are unchanged.
"""
import json
from pathlib import Path
from no_keypad_install import isolated

ROOT=Path(__file__).resolve().parent
PRIVATE=ROOT/'private/pin-off-persistence-20261119'
SNAPSHOT=PRIVATE/'pin-off-readiness.json'
driver=isolated('physical_restart_control.py','_pin_off_fresh_physical_restart')
driver.PRIVATE=PRIVATE
driver.PLAN,driver.AUTH_CLAIM,driver.RESET_CLAIM,driver.OBS_CLAIM=(PRIVATE/n for n in
    ('plan.json','authentication-attempt.json','restart-attempt.json','observation-attempt.json'))
driver.REQUIRED_PIN=False
driver.SOURCES=tuple(sorted(set(driver.SOURCES+('pin_off_restart_control.py','test_pin_off_restart_control.py','no_keypad_install.py'))))
driver.PROOFS=('docs/verification/physical-reconnect-startup-live-2026-11-19.json',
               'docs/verification/native-autofota-baseline-cleanup-live-2026-11-15.json',
               str(SNAPSHOT.relative_to(ROOT.parent)).replace('\\','/'),
               'firmware-research/private/pin-off-persistence-20261119/source-bound-checks.json')

def main(argv=None):
    saved=json.loads(SNAPSHOT.read_text())
    driver.require(saved['pin_off_verified'] is True and len(saved['blocks'])==128,'Verified owner PIN-off snapshot required')
    driver.require(driver.trace.admit_quiescent(saved['state'],0) is False,'PIN-off current snapshot required')
    return driver.main(argv)

if __name__=='__main__':raise SystemExit(main())
