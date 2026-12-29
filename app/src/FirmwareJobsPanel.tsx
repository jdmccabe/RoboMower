import {useEffect,useRef,useState} from 'react'
import {api} from './api'
import {OwnerSessionNotice,useOwnerSession} from './OwnerSessionNotice'
import {ownerSession} from './ownerSession'
import {useNearbyReport} from './useNearbyReport'
import {useDisplay} from './preferenceContext'
import FirmwareInspectionReport,{type FirmwareInspectionHistory} from './FirmwareInspectionReport'
import FirmwareTransferDetails,{type TransferDiagnostics} from './FirmwareTransferDetails'
import type {Workspace} from './types'

type Status='review'|'reserved'|'running'|'verified'|'not_activated'|'uncertain'
type Job={id:string;mode:'diagnostic'|'restore';status:Status;revision:number;created_at:string;phase:string|null;
  operation?:'install'|'wifi_delivery'|'logger';network?:{bind:string;client_ip:string;port:number};delivery?:'wifi_uploaded'|'already_cached';
  expected_before_sha256:string;expected_after_sha256:string;verified_image_sha256?:string;
  worker_attempts:number;worker_pid?:number|null;review_expires_at?:string;last_error:string|null;steps:Record<string,{status:'claimed'|'completed';attempts:number;written?:number;checked?:number}>;
  inspections?:FirmwareInspectionHistory;can_close_before_activation?:boolean;closed_at?:string;transfer_diagnostics?:TransferDiagnostics}
type Report={status:'not_connected'}|{status:'ready';mower_id:string;jobs:Job[];native_busy:boolean;execution_available:boolean;inspection_available?:boolean;handoff_uncertain?:boolean;
  wifi_delivery_available?:boolean;saved_pin?:{saved:boolean;error:string|null}}
const statusName:Record<Status,string>={review:'Review only',reserved:'Worker reserved',running:'In progress',
  verified:'Image verified',not_activated:'Not activated',uncertain:'Needs review'}
const phaseName:Record<string,string>={preflight:'Check mower and image',sources:'Verify signed sources',stage:'Stage installer',
  restart:'Restart once',startup:'Observe startup',image:'Verify complete image',retire:'Retire owned installer',logout:'Verify logout',
  listener:'Approve temporary firewall and start listener',redirect:'Set temporary update server',transfer:'Upload signed files',restore_endpoint:'Restore Husqvarna server'}
const errorName:Record<string,string>={preflight_failed:'The preflight did not pass.',source_verification_failed:'The signed sources were not verified.',
  connection_lost:'The connection was lost.',worker_stopped:'The worker stopped.',invalid_result:'The result could not be verified.',
  launch_failed:'The worker could not start.',launch_cancelled:'Cancelled before a worker started.',
  closed_before_activation:'The worker stopped before claiming activation. The job was closed locally.'}

export default function FirmwareJobsPanel({workspace:w}:{workspace:Workspace}) {
  const display=useDisplay(),{report,loadError,acceptReport}=useNearbyReport<Report>(w,'firmware-jobs')
  const [reviewId,setReviewId]=useState<string|null>(null),[checks,setChecks]=useState({safe_space:false,pico_detached:false,keep_stopped:false})
  const [busy,setBusy]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState(''),sending=useRef(false)
  const [network,setNetwork]=useState({bind:'',client_ip:'',port:'18443'}),[pin,setPin]=useState(''),[rememberPin,setRememberPin]=useState(false)
  const selectedMower=useRef(w.snapshot.mower.id)
  useEffect(()=>{selectedMower.current=w.snapshot.mower.id},[w.snapshot.mower.id])
  const sample=report?.status==='ready'&&report.mower_id===w.snapshot.mower.id?report:null
  const pc=w.access_role!=='phone',review=sample?.jobs.find(job=>job.id===reviewId&&job.status==='review')
  const session=useOwnerSession(w)
  useEffect(()=>{if(sample)ownerSession.delivery(w,sample.jobs)},[w,sample])
  async function send(kind:'review'|'review-wifi'|'start'|'start-wifi'|'start-logger'|'cancel-unstarted'|'inspect'|'close-before-activation',body:Record<string,unknown>) {
    if(sending.current||!pc||w.mode!=='live')return
    sending.current=true;setBusy(true);setError('');setNotice('')
    if(kind==='start'||kind==='start-wifi'||kind==='start-logger'){setReviewId(null);setPin('')}
    try{
      if(kind==='start-wifi')body={...body,pin:ownerSession.begin(w,'wifi',String(body.job_id),pin,rememberPin&&!!pin),remember_pin:rememberPin&&!!pin}
      const result=await api<Report>(`firmware-jobs/${kind}`,{...body,expected_mower_id:w.snapshot.mower.id})
      if(kind==='start-wifi'&&(result.status!=='ready'||result.handoff_uncertain||result.mower_id!==w.snapshot.mower.id))ownerSession.failed(String(body.job_id))
      if(selectedMower.current!==w.snapshot.mower.id)return
      if(result.status!=='ready'||result.mower_id!==w.snapshot.mower.id)throw new Error('The selected mower changed. Reload its firmware jobs.')
      acceptReport(result)
      if(kind==='review'||kind==='review-wifi'){setReviewId(body.request_id as string);setPin('');setChecks({safe_space:false,pico_detached:false,keep_stopped:false})}
      if(kind==='inspect')setNotice('Inspection request finished. The saved report shows whether a complete read was obtained. The job remains unresolved.')
      if(kind==='close-before-activation')setNotice('Job closed before activation. Other app operations can resume.')
      if(kind==='start'||kind==='start-logger')setNotice(result.handoff_uncertain?'The process handoff is uncertain. Do not submit another installation; inspect the saved job.':
        'Installation requested. The saved steps and complete-image proof determine the outcome; this response does not mean installation finished.')
      if(kind==='start-wifi')setNotice(result.handoff_uncertain?'The delivery handoff is uncertain. Inspect the saved job before another request.':
        'Package delivery requested. Watch for Windows administrator approval. The saved steps and independent readback determine the outcome; no installation was requested.')
    }catch(cause){if(kind==='start-wifi')ownerSession.failed(String(body.job_id));setError(cause instanceof Error?cause.message:'The firmware request did not complete.')}
    finally{setPin('');setRememberPin(false);sending.current=false;setBusy(false)}
  }
  return <section className="panel firmware-inventory" aria-label="Firmware installation jobs">
    <h3>Firmware installation jobs</h3>
    {w.mode!=='live'?<p>Connect your mower account to inspect its saved installation jobs.</p>:<>
      {loadError&&<p className="notice error" role="alert">{loadError}</p>}
      {error&&<p className="notice error" role="alert">{error}</p>}
      {notice&&<p className="notice" role="status">{notice}</p>}
      {sample?.native_busy&&<p className="notice">A firmware job owns the nearby connection. Interactive Pause remains available.</p>}
      {pc&&sample?.execution_available&&<>
        <p>Open a prepared logger update below. The diagnostic text patch and its restore use an older firmware version.</p>
        {sample.jobs.filter(job=>job.operation==='logger'&&job.status==='review'&&job.id!==reviewId&&Date.parse(job.review_expires_at??'')>Date.now()).map(job=>
          <button key={job.id} className="button" disabled={busy||sample.native_busy}
            onClick={()=>{setReviewId(job.id);setPin('');setRememberPin(false);setChecks({safe_space:false,pico_detached:false,keep_stopped:false})}}>Review logger timing update</button>)}
        <div className="toolbar-actions">
          <button className="button secondary" disabled={busy||sample.native_busy} onClick={()=>void send('review',{request_id:crypto.randomUUID(),mode:'diagnostic'})}>Review diagnostic install</button>
          <button className="button secondary" disabled={busy||sample.native_busy} onClick={()=>void send('review',{request_id:crypto.randomUUID(),mode:'restore'})}>Review baseline restore</button>
        </div>
        {sample.wifi_delivery_available&&<details className="firmware-reference"><summary>Deliver signed packages over Wi-Fi</summary>
          <p>Use current addresses from your router. Both devices must be on the same private LAN. The PC opens a temporary port for only the mower, then restores Husqvarna’s update server and removes the firewall rule. Files already on the mower are verified and preserved.</p>
          <div className="editor-fields">
            <label>PC LAN IPv4 address<input autoComplete="off" value={network.bind} onChange={e=>setNetwork({...network,bind:e.target.value})}/></label>
            <label>Mower LAN IPv4 address<input autoComplete="off" value={network.client_ip} onChange={e=>setNetwork({...network,client_ip:e.target.value})}/></label>
            <label>Transfer TCP port<input inputMode="numeric" value={network.port} onChange={e=>setNetwork({...network,port:e.target.value})}/></label>
          </div>
          <p className="small-note">The LAN protocol uses native service authentication over TCP. This is a local transfer, without TLS. Bluetooth verifies every saved byte afterward.</p>
          <div className="toolbar-actions">{(['diagnostic','restore'] as const).map(mode=><button key={mode} className="button secondary"
            disabled={busy||sample.native_busy||!network.bind.trim()||!network.client_ip.trim()||!/^\d+$/.test(network.port)||Number(network.port)<1024||Number(network.port)>65535}
            onClick={()=>void send('review-wifi',{request_id:crypto.randomUUID(),mode,network:{bind:network.bind.trim(),client_ip:network.client_ip.trim(),port:Number(network.port)}})}>
            {mode==='diagnostic'?'Review diagnostic file delivery':'Review restore file delivery'}</button>)}</div>
        </details>}
        {review&&<fieldset disabled={busy} className="native-owner-pin firmware-reference">
          <legend>{review.operation==='logger'?'Logger timing update':review.operation==='wifi_delivery'?'Signed file delivery review':review.mode==='diagnostic'?'Diagnostic install review':'Baseline restore review'}</legend>
          {review.operation==='logger'?<>
            <p>Keep the mower stopped near this PC with phone Bluetooth off. The app checks the retained restore and its signature, transfers the signed timing update over Bluetooth, restarts once and verifies the running firmware. Sampling stays at 2.5 seconds.</p>
            <label>Mower PIN for this installation<input type="password" inputMode="numeric" autoComplete="off" maxLength={4} value={pin} onChange={e=>setPin(e.target.value.replace(/\D/g,''))}/></label>
            <p className="small-note">The PIN is used once and discarded. No movement is requested.</p>
          </>:review.operation==='wifi_delivery'?<>
            <p>Keep the mower within Bluetooth range and on Wi-Fi. This uploads files only. It verifies the complete unchanged firmware and signed files; installation requires its own later review.</p>
            <p>PC {review.network?.bind}:{review.network?.port} · mower {review.network?.client_ip}</p>
            <label>Mower PIN for the Wi-Fi connection<input type="password" inputMode="numeric" autoComplete="off" maxLength={4} value={pin} onChange={e=>setPin(e.target.value.replace(/\D/g,''))}/></label>
            <OwnerSessionNotice workspace={w}/>
            {session==='empty'&&<p className="small-note">{sample.saved_pin?.saved?'A PIN saved with Windows encryption will be used if this field is empty.':
              'Enter four digits if files need uploading. No PIN is sent when the exact files are already cached.'} This protocol login is separate from the mower’s keypad PIN setting.</p>}
            {sample.saved_pin?.error&&<p className="notice error">{sample.saved_pin.error}</p>}
            <label className="native-pin-checkbox"><input type="checkbox" checked={rememberPin} onChange={e=>setRememberPin(e.target.checked)}/>Save this PIN with Windows encryption after a verified login and logout.</label>
          </>:<p>Keep the mower within Bluetooth range. The worker repeats its identity, battery, stopped-state, signed-file and complete-image checks before activation. No PIN or Pico is used.</p>}
          <dl className="definition-list"><dt>Required before image</dt><dd><code>{review.expected_before_sha256}</code></dd>
            <dt>Target image</dt><dd><code>{review.expected_after_sha256}</code></dd></dl>
          {review.review_expires_at&&<p className="small-note">Review expires {display.date(review.review_expires_at)}</p>}
          <label className="native-pin-checkbox"><input type="checkbox" checked={checks.safe_space} onChange={e=>setChecks({...checks,safe_space:e.target.checked})}/>The mower is in a safe space; wheel and blade motion is permitted.</label>
          <label className="native-pin-checkbox"><input type="checkbox" checked={checks.pico_detached} onChange={e=>setChecks({...checks,pico_detached:e.target.checked})}/>The Pico and its signal leads are completely disconnected.</label>
          <label className="native-pin-checkbox"><input type="checkbox" checked={checks.keep_stopped} onChange={e=>setChecks({...checks,keep_stopped:e.target.checked})}/>I will keep the mower stopped and preserve power during the test.</label>
          {review.operation==='logger'?<button className="button" disabled={busy||!Object.values(checks).every(Boolean)||sample.native_busy||session==='pending'||pin.length!==4||!(Date.parse(review.review_expires_at??'')>Date.now())}
            onClick={()=>void send('start-logger',{job_id:review.id,expected_revision:review.revision,...checks,pin})}>Install logger timing update</button>:
          <button className="button" disabled={busy||!Object.values(checks).every(Boolean)||sample.native_busy||(review.operation==='wifi_delivery'&&(session==='pending'||pin.length>0&&pin.length!==4))}
            onClick={()=>void send(review.operation==='wifi_delivery'?'start-wifi':'start',{job_id:review.id,expected_revision:review.revision,...checks,
              ...(review.operation==='wifi_delivery'?{pin:pin||null,remember_pin:rememberPin}:{})})}>{review.operation==='wifi_delivery'?'Deliver and verify signed files':review.mode==='diagnostic'?'Install diagnostic text patch':'Restore exact baseline'}</button>}
        </fieldset>}
      </>}
      {sample?.jobs.length?sample.jobs.map(job=><article key={job.id} className="firmware-reference">
        <div className="panel-heading"><h4>{job.operation==='logger'?'Logger timing update':job.operation==='wifi_delivery'?
          (job.mode==='diagnostic'?'Diagnostic file delivery':'Restore file delivery'):
          (job.mode==='diagnostic'?'Diagnostic text patch':'Exact baseline restore')}</h4>
          <span className={`badge ${job.status==='verified'?'ready':'planned'}`}>{job.operation==='wifi_delivery'&&job.status==='verified'?'Signed files verified':statusName[job.status]??'Unknown status'}</span>
        </div>
        <p className="small-note">Created {display.date(job.created_at)}</p>
        {job.operation==='wifi_delivery'&&<p>{job.delivery==='wifi_uploaded'?'Signed files uploaded over Wi-Fi and independently verified.':job.delivery==='already_cached'?
          'The exact files were already cached; verified over Bluetooth without a Wi-Fi transfer.':'File delivery only; no firmware installation is requested.'}</p>}
        {job.operation==='logger'&&job.status==='verified'&&<p>Firmware verified. Stationary timing and Wi-Fi delivery still require separate checks.</p>}
        {job.operation==='logger'&&job.steps.sources?.checked!==undefined&&
          <p>Update written {job.steps.sources.written?.toLocaleString()} / 266,496 bytes · Files read back {job.steps.sources.checked.toLocaleString()} / 532,992 bytes</p>}
        {job.operation==='logger'&&job.status==='review'&&!(Date.parse(job.review_expires_at??'')>Date.now())&&<p>Review expired. A fresh mower check is required.</p>}
        {pc&&sample.execution_available&&job.operation!=='logger'&&job.status==='review'&&job.id!==reviewId&&<button className="button secondary" disabled={busy||sample.native_busy}
          onClick={()=>{setReviewId(job.id);setPin('');setRememberPin(false);setChecks({safe_space:false,pico_detached:false,keep_stopped:false})}}>Open saved review</button>}
        {pc&&sample.execution_available&&(job.status==='review'||job.status==='reserved'&&!job.worker_pid&&!Object.keys(job.steps).length)&&
          <button className="button secondary" disabled={busy} onClick={()=>void send('cancel-unstarted',{job_id:job.id,expected_revision:job.revision})}>Cancel unstarted job</button>}
        {job.status==='uncertain'&&<p className="notice error">{job.can_close_before_activation?
          'This job never claimed activation. It can be closed once its worker has stopped.':
          job.operation==='wifi_delivery'?'The transfer, update server or cleanup is unverified. This job remains blocked for inspection and will not run again automatically.':
            'Activation may have started. This job will not run again automatically; its current image and installer state need verification.'}</p>}
        {pc&&job.can_close_before_activation&&<div className="toolbar-actions">
          <button className="button secondary" disabled={busy} onClick={()=>void send('close-before-activation',{job_id:job.id,expected_revision:job.revision})}>Close job before activation</button>
          <p className="small-note">An active worker blocks closure. This local action checks that no activation was claimed and sends no mower command.</p>
        </div>}
        {pc&&sample.inspection_available&&job.operation!=='logger'&&(job.status==='running'||job.status==='uncertain')&&<div className="toolbar-actions">
          <button className="button secondary" disabled={busy} onClick={()=>void send('inspect',{request_id:crypto.randomUUID(),job_id:job.id,expected_revision:job.revision})}>
            {busy?'Reading firmware state…':'Read current firmware state'}</button>
          <p className="small-note">Keep the mower stopped nearby. An active installation blocks this read. No firmware action or PIN request is sent.</p>
        </div>}
        {job.last_error&&<p>{errorName[job.last_error]??'The job requires inspection.'}</p>}
        <FirmwareTransferDetails report={job.transfer_diagnostics}/>
        <dl className="definition-list">
          <dt>Current step</dt><dd>{job.phase?phaseName[job.phase]??'Unknown step':'Not started'}</dd>
          <dt>Verified image</dt><dd><code>{job.verified_image_sha256??'Not established'}</code></dd>
        </dl>
        <details><summary>Review and step history</summary><dl className="definition-list">
          <dt>Job ID</dt><dd><code>{job.id}</code></dd>
          <dt>Reviewed before image</dt><dd><code>{job.expected_before_sha256}</code></dd>
          <dt>Reviewed target image</dt><dd><code>{job.expected_after_sha256}</code></dd>
          {Object.entries(job.steps).map(([phase,step])=><div className="definition-pair" key={phase}>
            <dt>{phaseName[phase]??phase}</dt><dd>{step.status==='completed'?'Completed':'Claimed before work'} · {step.attempts} attempt</dd>
          </div>)}
        </dl><p className="small-note">A phase claim reserves its one attempt; it does not establish that a command executed.</p></details>
        {job.closed_at&&<p className="small-note">Closed {display.date(job.closed_at)}</p>}
        <FirmwareInspectionReport history={job.inspections} closedBeforeActivation={job.last_error==='closed_before_activation'}/>
      </article>):<p>{loadError?'Saved installation jobs are unavailable.':sample?'No installation jobs are saved for this mower.':'Loading saved installation jobs…'}</p>}
      <p className="small-note">{pc&&sample?.execution_available?'Opening this screen reads saved history only. Installation requires an explicit reviewed request; failed or uncertain attempts are never retried automatically.':
        w.access_role==='phone'?'Run firmware installation reviews from the PC. This phone view reads saved history only.':'The fixed firmware worker is not configured on this PC. Saved history remains available.'}</p>
    </>}
  </section>
}
