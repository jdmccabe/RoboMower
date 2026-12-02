"""Bounded public keep-alive before the unchanged one-use owner installer.

No login,write,stage,restart,motion or setting operation exists in the keeper.
It must positively close its link and release the native lease before launch.
"""
import argparse,asyncio,json,struct,threading,time
from hashlib import sha256
from pathlib import Path
import native_log_reconnect_host as h
from record_json import save

READS=frozenset(h.install.owner.OPS.values())|{(96,0),(4698,10),(4674,2),(5826,1),(4956,0)}
class PublicSession(h.host.StatusSession):
 def prepare_request(self,packet):
  if h.install.valid_frame(packet) and packet[8]==1 and len(packet)>=20:
   op,data=tuple(struct.unpack_from('<HH',packet,12)),packet[18:-2]
   h.install.owner.require(op in READS,'Keeper permits only fixed public readiness,hash and capacity reads.')
   if op==(4956,0):
    h.install.owner.require(self.identity_verified and self.image_verified and data==b'\0','Full image proof before public capacity.')
    self.allowed.add((op,data));self.inspection.add((op,data))
    try:return super().prepare_request(packet)
    finally:self.allowed.discard((op,data))
  return super().prepare_request(packet)

def capacity(raw):
 h.install.owner.require(len(raw)==28,'Exact volume0 capacity required.')
 total,used,blocks,free,allocated,deleted,result=struct.unpack('<6Ii',raw)
 h.install.owner.require(result==0 and 0<used<=total and free>=4 and total-used>=1057280,'Unchanged owner-package storage reserve required.')
 return dict(total=total,used=used,free_blocks=free,blocks=blocks)

class Handoff:
 def __init__(self,delegate):
  self.delegate=delegate;self.stop=threading.Event();self.finished=threading.Event();self.ready=threading.Event();self.lock=threading.Lock()
  self.closed=False;self.used=False;self.error=None
 def execute(self,pin):
  try:
   with self.lock:
    h.install.owner.require(not self.used and self.ready.is_set(),'Only one live prepared handoff.')
    self.used=True
   self.stop.set()
   h.install.owner.require(self.finished.wait(35) and self.closed and self.error is None,'Keeper closure/lease release unconfirmed;no installer launch.')
   self.delegate(pin)
  except Exception as error:
   h.update.form.STATE.update(phase='launcher_review_required',errorType=type(error).__name__)
   h.update.form.save_state()
  finally:pin=None

class Keeper(Handoff):
 def __init__(self,run):
  super().__init__(h.host.execute_form);self.run=Path(run);self.record=dict(status='KEEPER_PENDING',hardware_contacted=False,pin_requests=0,settings_requests=0,firmware_requests=0,motion_requests=0)
 def persist(self):save(self.run/'keepalive-state.json',self.record)
 async def maintain(self):
  owner=h.install.owner;item=h.package.assets('diagnostic');device=h.install.BLEDevice(owner.ADDRESS,'AM440 iQ',None)
  async with h.install.BleakClient(device,timeout=12,pair=False,winrt={'use_cached_services':False,'address_type':'public'}) as client:
   session=PublicSession(client);self.record['transport']=session.report;self.record['hardware_contacted']=True
   await client.start_notify(h.install.READ,session.receive)
   try:
    await asyncio.sleep(5);await owner.identity(session);await session.rpc((4674,2))
    self.record['before']=await owner.snapshot(session);h.install.admit(self.record['before'],0)
    self.record['blocks']=[];await owner.fingerprints(session,item['before'],self.record['blocks'],self.persist)
    self.record['capacity']=capacity(await session.rpc((4956,0),b'\0'))
    self.record['status']='PUBLIC_KEEPER_READY_FOR_ONE_OWNER_FORM';self.record['keepalives']=0;self.persist();self.ready.set()
    deadline=time.monotonic()+1200;next_read=time.monotonic()+5
    while not self.stop.is_set():
     h.install.owner.require(time.monotonic()<deadline,'Twenty-minute public keeper deadline reached.')
     if time.monotonic()>=next_read:
      h.install.owner.require(await session.rpc((4674,2))==b'','Temporary KeepAlive refused.')
      self.record['keepalives']+=1;next_read=time.monotonic()+5
      if self.record['keepalives']%12==0:
       self.record['current']=await owner.snapshot(session);h.install.admit(self.record['current'],0)
      self.persist()
     await asyncio.sleep(.1)
    self.record['status']='PUBLIC_KEEPER_CLOSING_BEFORE_OWNER_HELPER'
   finally:
    await session.close_link();raw=bytes.fromhex(session.report.get('close_link_response',''))
    self.closed=h.install.valid_frame(raw) and raw[8]==0 and raw[10:-2]==b'\3\1'+session.channel.to_bytes(4,'little')
    self.record['link_close_verified']=self.closed
    if client.is_connected:await client.stop_notify(h.install.READ)
    self.persist()
    h.install.owner.require(self.closed,'Keeper close was not confirmed;no handoff.')
 def worker(self):
  owner=h.install.owner
  try:
   with owner.NativeOperationGate(threading.Lock(),owner.ReadOnlyJobs(owner.APP_PRIVATE/'observations.sqlite3'),owner.APP_PRIVATE/'native-activity.lock'):
    asyncio.run(asyncio.wait_for(self.maintain(),1440))
   self.record['native_lease_released']=True
  except Exception as error:
   self.error=type(error).__name__;self.record.update(status='PUBLIC_KEEPER_STOPPED_NO_INSTALL',error_type=self.error)
  finally:
   try:self.persist()
   finally:self.finished.set()
 def start(self):
  self.thread=threading.Thread(target=self.worker,daemon=False);self.thread.start()
  deadline=time.monotonic()+240
  while not self.ready.wait(.1):
   h.install.owner.require(not self.finished.is_set() and time.monotonic()<deadline,'Public readiness failed before opening the PIN form.')

def serve(run):
 h.release.verify_release();h.update.target(run)
 h.install.claim(run,'keepalive-source.json',dict(source_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),release_sha256=h.release.digest(h.release.release.RELEASE),maximum_wait_seconds=1200,encryption_added=False))
 keeper=Keeper(run)
 try:
  keeper.start();h.update.execute=keeper.execute;h.update.LIFETIME=1200
  original=h.update.Handler
  class LiveHandler(original):
   def reply(self,code,text):
    super().reply(code,text.replace('This form remains available for twelve hours.','This form remains available for twenty minutes while its verified connection is kept awake.'))
   def do_GET(self):
    if h.update.form.STATE.get('phase')=='awaiting_local_input' and keeper.finished.is_set():
     self.reply(503,'The verified mower connection is no longer available. Nothing submitted.');return
    super().do_GET()
   def do_POST(self):
    if keeper.finished.is_set():
     self.reply(503,'The verified mower connection is no longer available. Nothing submitted.');return
    super().do_POST()
  h.update.Handler=LiveHandler
  h.update.serve(run)
 finally:
  keeper.stop.set()
  if hasattr(keeper,'thread'):keeper.thread.join(35)
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--run',type=Path,required=True);a=p.parse_args();serve(a.run.resolve(strict=True))
