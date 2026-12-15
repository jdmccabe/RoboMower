"""Run and retain offline proofs for the exact survey pair. No mower I/O."""
import os
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parent
PRIVATE=ROOT/'private/survey-20261214/revision-02'


def run(name, pattern, *, signed=False):
    path=PRIVATE/name
    if path.exists():raise ValueError('Preserve previous proof '+name)
    env=dict(os.environ,RML_NATIVE_PAIR=str(PRIVATE/'pair-01'))
    if signed:env['NATIVE_DELIVERY_SIGNED_CHECK']='1'
    result=subprocess.run([sys.executable,'-m','unittest','discover','-s',str(ROOT),'-p',pattern],
                          stdout=subprocess.PIPE,stderr=subprocess.STDOUT,env=env,cwd=ROOT.parent)
    path.write_bytes(result.stdout)
    print(name,result.returncode,flush=True)
    if result.returncode:raise RuntimeError(result.stdout.decode(errors='replace'))


if __name__=='__main__':
    if '--signed' in sys.argv:
        run('staging-tests.txt','test_survey_staging.py',signed=True)
    else:
        for name,pattern in [('logger-tests.txt','test_survey_logger.py'),
                             ('worker-tests.txt','test_survey_worker.py'),
                             ('timing-tests.txt','test_survey_cadence.py'),
                             ('host-tests.txt','test_survey_host.py')]:
            run(name,pattern)
