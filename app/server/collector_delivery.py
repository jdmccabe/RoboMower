"""App delivery facade. Both transports retain separate explicit commissioning."""
from pathlib import Path
from .collector_runtime import CollectorListener as RpcListener
from .collector_http import CollectorHttpListener,PLAN as HTTP_PLAN

class CollectorListener:
    def __init__(self,root,*,protect=None):
        self.root=Path(root);self.rpc=RpcListener(root,protect=protect);self.http=CollectorHttpListener(root,protect=protect)
    def start(self):
        self.rpc.start();self.http.start()
    def status(self,mower_id=None):
        legacy=self.rpc.status(mower_id)
        if not (self.root/HTTP_PLAN).exists():return legacy
        current=self.http.status(mower_id)
        current['legacy_receiver']={key:legacy.get(key) for key in ('state','last_received_at','last_error')}
        return current
    def close(self):
        self.http.close();self.rpc.close()
