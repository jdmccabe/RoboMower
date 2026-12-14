import {useState} from 'react'
import {House, Pause, Play, RefreshCw, TriangleAlert, X} from 'lucide-react'
import type {MaintenancePhase,ParkPhase, Workspace} from './types'
import {commandStatuses,isProfileEdit,profileEditLabels} from './display'
import {useDisplay} from './preferenceContext'
import {operatorSettingLabels} from './nativeSettingLabels'
import './controls.css'

export type Action = (endpoint:string, body?:unknown) => Promise<boolean>
const names:Record<string,string> = {Start:'Timed mowing', StartInWorkArea:'Mow one area', ResumeSchedule:'Resume schedule',
  ParkAtMaintenancePoint:'Park at Maintenance Point',
  SetStayOutZone:'Save zone state',
  SetNativeSpotSensitivity:'Spot-cutting sensitivity',
  SetNativeOperatorSetting:'Nearby setting',
  Pause:'Pause', Park:'Timed parking', ParkUntilNextSchedule:'Park until next schedule', ParkUntilFurtherNotice:'Park until further notice', ScheduleException:'Temporary schedule exception', ConfirmError:'Acknowledge error',SetCalendar:'Save schedule',SetArea:'Save area settings',SetHeadlight:'Save headlight mode',SetGlobalHeight:'Save height level',ResetBladeCounter:'Reset blade-use counter',ActivateProfile:'Activate mowing profile',...profileEditLabels}
const text = (value:string|null|undefined) => value ? value.toLowerCase().replaceAll('_',' ') : 'not reported'
const parkReports:Record<ParkPhase,string> = {
  park_requested:'The mower reports a Park override. Waiting for a travel or charger report.',
  travelling:'The mower reports Going home. Waiting for a charger report.',
  charging:'The mower reports it is charging.',
  docked:'The mower reports it is parked at the charger.',
  stopped:'The mower reports a stop or pause. Charger arrival is unconfirmed.',
  fault:'The mower reports a fault. Check Recovery for details.',
  awaiting:'Waiting for a travel or charger report.',
  offline:'The mower is offline. Waiting for a connected status report.',
  stale:'The check returned a cached or out-of-order report.',
  unknown:'A connected report with a usable timestamp is needed.',
}

const maintenanceReports:Record<MaintenancePhase,string> = {
  unknown:'A connected mower report with a usable timestamp is needed.',
  offline:'The mower is offline. Maintenance-point travel is unconfirmed.',
  stale:'This status is cached or out of order. Waiting for a newer report.',
  fault:'The mower reports a fault. Check Recovery before another request.',
  manual_action:'The mower reports a stop or pause. Its normal controls may require manual action.',
  at_charger:'The mower is still reported at the charger. Maintenance-point arrival is unconfirmed.',
  satellite_search:'The mower is in maintenance mode and searching for satellites.',
  travelling:'The mower reports travel in maintenance mode. Arrival is unconfirmed.',
  parked_reported:'The mower reports stopped in maintenance mode. Confirm that it is at your maintenance point.',
  requested:'The mower reports maintenance mode. Waiting for travel or a stopped-in-garden report.',
  awaiting:'Waiting for the mower to report maintenance mode.',
}

export function CommandResult({workspace:w,act,busy,kind}:{workspace:Workspace;act:Action;busy:boolean;kind?:string}) {
  const display=useDisplay()
  const command = kind?w.commands?.find(item=>item.kind===kind):w.commands?.[0]
  if(!command) return null
  const v = command.verification
  const profile=command.profile_verification
  const activation=command.kind==='ActivateProfile'
  const profileEdit=isProfileEdit(command.kind)
  const counter=command.kind==='ResetBladeCounter',maintenance=command.kind==='ParkAtMaintenancePoint'
  const nativeKind=['SetNativeSpotSensitivity','SetNativeOperatorSetting'].includes(command.kind),native=command.native_verification
  const operator=command.kind==='SetNativeOperatorSetting'
  const nativeLabel=operator?operatorSettingLabels[String(command.params.setting)]??'Native setting':'sensitivity'
  const park = ['Park','ParkUntilNextSchedule','ParkUntilFurtherNotice','ScheduleException'].includes(command.kind)
  const lastPark = v?.newer_source_status ? null : v?.park?.last_evidence
  const settings = ['SetCalendar','SetArea','SetStayOutZone','SetHeadlight','SetGlobalHeight'].includes(command.kind)
  let message=command.message
  if (command.status==='accepted') {
    if (maintenance) message='Husqvarna accepted the maintenance-point request. Arrival is not yet verified.'
    else if (park) message='Husqvarna accepted the Park request.'
    else if (activation) message='Husqvarna accepted the profile switch.'
    else if (profileEdit) message='Husqvarna accepted the profile edit.'
  }
  return <section className={`command-result command-${command.status}`} aria-label="Latest command" role="status">
    <div className="command-result-heading"><strong>{operator?nativeLabel:names[command.kind] ?? command.kind}</strong><span className="badge">{native?.matches===true?'Value verified':commandStatuses[command.status]}</span></div>
    <p>{message}</p>
    {native&&<p>Stored {nativeLabel}: {native.after_display??(native.after_value===null?'Unavailable':String(native.after_value))}.
      <small>{native.observed_at?`Read ${display.date(native.observed_at,true)}.`:'A fresh native readback is needed.'} This checks the stored setting.</small></p>}
    {command.owner_auth?.saved_pin&&<p>PIN saved with Windows encryption on this PC.</p>}
    {command.credential_error&&<p>{command.credential_error}</p>}
    {profile&&activation&&<p>{profile.matches===true?`Husqvarna now reports ${profile.name} as current. Review the loaded map and settings before mowing.`:
      profile.matches===false?`Husqvarna still reports ${profile.name} as current. The switch is unconfirmed.`:
      'Husqvarna has not reported a current profile.'}<small>Checked {display.date(profile.observed_at,true)}.</small></p>}
    {profile&&profileEdit&&<p>{profile.message}<small>Checked {display.date(profile.observed_at,true)}.</small></p>}
    {v&&counter&&<p>{v.matches===true?'A newer cloud report shows the blade-use counter at zero.':v.matches===false?'A newer cloud report still shows usage; the reset is not verified.':'A newer valid counter report is needed to verify the reset.'}<small>Reported counter: {typeof v.blade_usage_seconds==='number'?`${v.blade_usage_seconds.toLocaleString()} seconds`:'not available'}. Read {display.date(v.observed_at,true)}.</small></p>}
    {v && park && <p>{v.park ? parkReports[v.park.phase] : 'Saved Park status from an earlier check. Use Check status for a fresh report.'}
      {v.park && v.newer_source_status && <small>State {text(v.status.state)}. Activity {text(v.status.activity)}{v.status.error_code ? `. Error ${v.status.error_code}` : ''}.</small>}
      {lastPark && <small>Last fresh check {display.date(lastPark.observed_at,true)}. {parkReports[lastPark.phase]}</small>}
      <small>Checked {display.date(v.observed_at,true)}. Verify physical arrival separately.</small></p>}
    {v&&maintenance&&<p>{v.maintenance?maintenanceReports[v.maintenance.phase]:'Use Check status for a newer maintenance-point report.'}
      {v.maintenance?.last_evidence&&!v.newer_source_status&&<small>Last fresh report: {maintenanceReports[v.maintenance.last_evidence.phase]}</small>}
      <small>Checked {display.date(v.observed_at,true)}. A cloud report does not independently verify the physical destination.</small></p>}
    {v && !counter && !park && !maintenance && <p>{command.kind==='ResumeSchedule' && v.matches===true ? 'Schedule override cleared. Check the reported activity below.' : v.matches === true ? 'The latest cloud status matches the request.' : v.matches === false ? 'The requested state has not been reported yet.' : 'Inspect the reported state to check the result.'}
      {!settings&&<> State: {text(v.status.state)}; activity: {text(v.status.activity)}{v.status.error_code ? `; error ${v.status.error_code}` : ''}.</>}
      <small>Read {display.date(v.observed_at,true)}. {settings?'Compared with the cloud-reported settings.':'This does not verify physical motion.'}</small></p>}
    {command.verification_error && <p>{command.verification_error}</p>}
    {['accepted','uncertain','submitting'].includes(command.status)&&(!nativeKind||w.access_role!=='phone')&&<button className="button secondary" disabled={busy}
      onClick={()=>void act(nativeKind?`native-settings/${operator?'operator-setting':'spot-sensitivity'}/${command.id}/verify`:`commands/${command.id}/verify`,nativeKind?{expected_mower_id:w.snapshot.mower.id}:{})}>
      <RefreshCw size={14}/>{nativeKind?'Check reported setting':activation||profileEdit?'Check profile status':'Check status'}</button>}
  </section>
}

export function CommandPanel({workspace:w, act, busy}:{workspace:Workspace; act:Action; busy:boolean}) {
  const [panel,setPanel] = useState<'mow'|'park'|null>(null), [kind,setKind] = useState('Start')
  const [minutes,setMinutes] = useState(60), [area,setArea] = useState(w.snapshot.work_areas[0]?.workAreaId ?? 0)
  const disabled = busy || w.mode !== 'live' || w.snapshot.connected === false
  const timed = ['Start','StartInWorkArea','Park'].includes(kind)
  async function send(operation=kind) {
    const params:Record<string,number|string> = {}
    if(['Start','StartInWorkArea','Park'].includes(operation)) params.minutes=minutes
    if(operation === 'StartInWorkArea') {
      params.area_id=area
      if(w.installation_revision) params.expected_installation_revision=w.installation_revision
    }
    const success = await act('commands',{request_id:crypto.randomUUID(),expected_mower_id:w.snapshot.mower.id,kind:operation,params})
    if(success) setPanel(null)
  }
  function open(value:'mow'|'park') {setPanel(value);setKind(value === 'mow' ? 'Start' : 'ParkUntilNextSchedule')}
  return <div className="command-panel">
    <div className="mower-controls"><button disabled={disabled} onClick={()=>open('mow')}><Play size={17}/>Mow</button>
      <button disabled={disabled} onClick={()=>void send('Pause')}><Pause size={17}/>Pause</button>
      <button disabled={disabled} onClick={()=>open('park')}><House size={17}/>Park</button></div>
    {w.mode !== 'live' ? <p className="control-note">Connect your account to use mower controls.</p> : w.snapshot.connected === false && <p className="control-note">The mower is reported offline. Refresh its status before sending a command.</p>}
    {panel && <form className="command-options" aria-label={panel==='mow' ? 'Mowing options' : 'Parking options'} onSubmit={event=>{event.preventDefault();void send()}}>
      <button type="button" className="icon-button close-command" aria-label="Close command options" onClick={()=>setPanel(null)}><X size={15}/></button>
      <label>Action<select aria-label="Action" value={kind} onChange={event=>setKind(event.target.value)}>
        {(panel==='mow' ? ['Start',...(w.snapshot.capabilities.workAreas && w.snapshot.work_areas.length ? ['StartInWorkArea'] : []),'ResumeSchedule'] : ['ParkUntilNextSchedule','ParkUntilFurtherNotice','Park','ParkAtMaintenancePoint']).map(k=><option key={k} value={k}>{names[k]}</option>)}
      </select></label>
      {timed && <label>Duration (minutes)<input type="number" min="1" max="65000" step="1" required value={minutes} onChange={event=>setMinutes(event.target.valueAsNumber)}/></label>}
      {kind === 'StartInWorkArea' && <label>Work area<select aria-label="Work area" value={area} onChange={event=>setArea(Number(event.target.value))}>{w.snapshot.work_areas.map(a=><option key={a.workAreaId} value={a.workAreaId}>{a.name}</option>)}</select></label>}
      {kind === 'StartInWorkArea' && <p className="control-note">This area selection lasts only for the requested duration. The regular schedule can then resume in other areas.</p>}
      <p>{kind==='ParkAtMaintenancePoint'?'Travel to the saved maintenance point and stay there until you select another mode. The mower may leave its charger and move.':kind === 'ResumeSchedule' ? 'Remove the current override and follow the saved schedule.' : kind === 'ParkUntilFurtherNotice' ? 'Return to the charger and stay there until you resume.' : panel === 'mow' ? 'The mower may begin moving and cutting.' : 'The mower may drive back to its charger.'}</p>
      {kind==='ParkAtMaintenancePoint'&&<p className="control-note">Uses your existing account over the internet; nearby Bluetooth is not needed. The mower must have an installed maintenance point and a usable route. Normal mower errors and STOP requirements still apply.</p>}
      <button className="button primary" disabled={disabled || (timed && (!Number.isInteger(minutes)||minutes<1||minutes>65000))}>{names[kind]}</button>
    </form>}
    <CommandResult workspace={w} act={act} busy={busy}/>
  </div>
}

export function ConfirmError({workspace:w,act,busy}:{workspace:Workspace;act:Action;busy:boolean}) {
  const s=w.snapshot
  const allowed=w.mode==='live' && s.capabilities.canConfirmError===true && s.status.error_confirmable===true && !!s.status.error_code
  return <section className="panel"><TriangleAlert size={24}/><h3>Acknowledge a cleared error</h3>
    <p>{allowed ? `Error ${s.status.error_code} is reported confirmable. Fix its physical cause before acknowledging it. This action does not start mowing.` : 'The mower does not currently report a remotely confirmable error.'}</p>
    <button className="button secondary" disabled={busy||!allowed} onClick={()=>void act('commands',{request_id:crypto.randomUUID(),expected_mower_id:s.mower.id,kind:'ConfirmError',params:{error_code:s.status.error_code}})}>Acknowledge error</button>
    <CommandResult workspace={w} act={act} busy={busy}/>
  </section>
}
