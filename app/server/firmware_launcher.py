"""One child-process handoff for a reserved fixed firmware job; no watchdog retry."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess

from .commands import request_id
from .firmware_jobs import current_contract
from .map_locations import NativeLocationBridge,ROOT
from .public_reports import require
from .owner_pin import validate_pin


class FirmwareLauncher:
    def __init__(self,store,root=ROOT):
        self.store=store;self.root=Path(root)
        self.private=self.root/'app/private'
        self.python=self.root/'firmware-research/tools/ble-venv/Scripts/python.exe'
        self.script=self.root/'firmware-research/app_firmware_worker.py'
        self.reader=NativeLocationBridge(self.root)

    def configured(self,snapshot):
        return (self.store.path.resolve()==(self.private/'observations.sqlite3').resolve()
            and self.python.is_file() and self.script.is_file() and self.reader.configured(snapshot))

    def launch(self,job,lease):
        require(job.get('operation','install')=='install','Use the separately reviewed package delivery action.')
        return self._launch(job,lease,self.script,{'lease':lease})

    def wifi_configured(self,snapshot):
        return self.configured(snapshot) and (self.script.parent/'app_wifi_delivery_worker.py').is_file()

    def launch_wifi(self,job,lease,pin=None,remember_pin=False):
        require(job.get('operation')=='wifi_delivery' and type(remember_pin) is bool,'A reviewed Wi-Fi delivery is required.')
        if pin is not None:validate_pin(pin)
        return self._launch(job,lease,self.script.parent/'app_wifi_delivery_worker.py',
            {'lease':lease,'pin':pin,'remember_pin':remember_pin})

    def launch_logger(self,job,lease,pin):
        require(job.get('operation')=='logger','A reviewed logger job is required.')
        validate_pin(pin)
        return self._launch(job,lease,self.script.parent/'app_pull_worker.py',{'lease':lease,'pin':pin})

    def _launch(self,job,lease,script,document):
        request_id(job['id']);current_contract(job)
        require(job['status']=='reserved' and isinstance(lease,str) and 32<=len(lease)<=128,
                'A newly reserved firmware job is required.')
        require(self.store.path.resolve()==(self.private/'observations.sqlite3').resolve(),
                'Only the installed private journal can launch this worker.')
        run=self.private/'firmware-job-processes'/job['id'];run.mkdir(parents=True,exist_ok=False)
        digest=sha256(script.read_bytes()).hexdigest()
        command=[str(self.python),'-B',str(script),'--execute','--job',job['id'],'--source-sha256',digest]
        # Never put the lease in argv, an environment variable or a disk file.
        # No communicate(timeout), wait timeout, kill, resubmit or auto-restore.
        with (run/'worker.log').open('xb') as output:
            process=subprocess.Popen(command,cwd=script.parent,stdin=subprocess.PIPE,stdout=output,
                stderr=subprocess.STDOUT,creationflags=(subprocess.CREATE_NO_WINDOW|subprocess.CREATE_NEW_PROCESS_GROUP) if os.name=='nt' else 0)
            try:
                process.stdin.write((json.dumps(document)+'\n').encode('utf-8'));process.stdin.flush()
            finally:process.stdin.close()
        (run/'handoff.json').write_text(json.dumps({'job_id':job['id'],'pid':process.pid,'worker_sha256':digest,
            'scope':'Process handoff only; journal and full proof decide completion.'},indent=2),encoding='utf-8')
        return process.pid
