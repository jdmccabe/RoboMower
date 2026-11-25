"""Fresh PIN-off startup control using reader-tolerant local result commits.

Separate claims preserve the interrupted first control. Only local JSON
renames may repeat; authentication, reset and log controls remain one-shot.
"""
import pin_off_restart_control as prior
from no_keypad_install import isolated
from record_json import save

scope=isolated('pin_off_restart_control.py','_pin_off_robust_recording_control')
driver=scope.driver
driver.PRIVATE=prior.ROOT/'private/pin-off-recorded-restart-20261119'
driver.PLAN,driver.AUTH_CLAIM,driver.RESET_CLAIM,driver.OBS_CLAIM=(driver.PRIVATE/n for n in
    ('plan.json','authentication-attempt.json','restart-attempt.json','observation-attempt.json'))
driver.SOURCES=tuple(sorted(set(driver.SOURCES+('pin_off_recorded_restart.py','record_json.py','test_record_json.py'))))
driver.PROOFS=tuple(n for n in driver.PROOFS if not n.endswith('source-bound-checks.json'))+(
    'firmware-research/private/pin-off-recorded-restart-20261119/source-bound-checks.json',)
driver.trace.save=save
driver.observer.save=save


if __name__=='__main__':raise SystemExit(scope.main())
