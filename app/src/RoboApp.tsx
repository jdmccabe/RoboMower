import { lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { HashRouter, NavLink, Navigate, Route, Routes, useLocation } from 'react-router-dom'
import {Activity,ArrowDownToLine,ArrowRight,CalendarDays,Check,ChevronDown,CircleDot,Cpu,Database,
  FileText,Info,LayoutDashboard,Leaf,Menu,Pause,Play,Radio,RefreshCw,Search,Settings2,
  ShieldCheck,TriangleAlert,Workflow,Wrench,X} from 'lucide-react'
import catalogue from '../feature-catalogue.json'
import {faultName} from './recoveryPreview'
import { api } from './api'
import {ownerSession} from './ownerSession'
import {PreferencesProvider,PreferencesPanel} from './Preferences'
import {useDisplay} from './preferenceContext'
import {ActivityPanel,JobHistory,NotificationBell} from './Activity'
import {DiagnosticsPanel,DiagnosticCapture} from './Diagnostics'
import {HistoryPrivacy} from './HistoryPrivacy'
import {SchedulePage} from './SchedulePage'
import {ConnectionsView as Connections} from './ConnectionsView'
import {ConfirmError} from './CommandPanel'
import {MessageHistory, FaultCatalogue} from './CloudDetails'
import {MowerStatistics} from './MowerStatistics'
import {MaintenancePanel,DataTools,HelpPanel} from './LocalData'
import {Overview} from './Overview'
import {HeadlightSettings,GlobalHeightSettings} from './MowerSettings'
import {BladeCounter} from './BladeCounter'
import type { Feature, Screen, Snapshot, Workspace } from './types'
import './layout.css'
import './overview.css'

const screens = catalogue.screens as Screen[]
const icons:Record<string,typeof LayoutDashboard> = {overview:LayoutDashboard,schedule:CalendarDays,recovery:ShieldCheck,history:Activity,automations:Workflow,mower:Wrench,firmware:Cpu,connections:Radio,settings:Settings2}
const stageName = { ready: 'Available', planned: 'Planned', research: 'Needs research' }
const routeName: Record<string, string> = { app: 'App', cloud: 'Cloud', local: 'Nearby link', 'cloud-local': 'Cloud / nearby', firmware: 'Mower firmware' }
const Simulation=lazy(()=>import('./Simulation'))
const RecoveryDryRun=lazy(()=>import('./RecoveryDryRun'))
const AutomationActivity=lazy(()=>import('./AutomationActivity'))
const WeatherRulesPanel=lazy(()=>import('./WeatherRulesPanel'))
const RecoveryReference=lazy(()=>import('./RecoveryReference'))
const StartRequirementsPanel=lazy(()=>import('./StartRequirementsPanel'))
const StopHistory=lazy(()=>import('./StopHistory'))
const FirmwareInventoryPanel=lazy(()=>import('./FirmwareInventoryPanel'))
const FirmwarePreflightPanel=lazy(()=>import('./FirmwarePreflightPanel'))
const FirmwareJobsPanel=lazy(()=>import('./FirmwareJobsPanel'))
const HealthPanel=lazy(()=>import('./HealthPanel'))
const NativeSettingsPanel=lazy(()=>import('./NativeSettingsPanel'))
const SecurityPanel=lazy(()=>import('./SecurityPanel'))
const TelemetryHistory=lazy(()=>import('./TelemetryHistory'))
const MowingProfiles=lazy(()=>import('./MowingProfiles'))
const PhoneAccessPanel=lazy(()=>import('./PhoneAccessPanel'))
const title = (v: string | null | undefined) => v ? v.toLowerCase().replaceAll('_', ' ').replace(/^./, c => c.toUpperCase()) : 'Not reported'
const age = (v: string) => {const seconds=Math.max(0,Math.floor((Date.now()-Date.parse(v))/1000));return seconds < 60 ? `${seconds}s old` : seconds < 3600 ? `${Math.floor(seconds/60)}m old` : `${Math.floor(seconds/3600)}h old`}
const field = (v: unknown) => v === undefined || v === null ? 'Not reported' : typeof v === 'object' ? JSON.stringify(v) : String(v)
type Action = (endpoint: string, body?: unknown) => Promise<boolean>

function Badge({ children, tone = '' }: { children: ReactNode; tone?: string }) {
  return <span className={`badge ${tone}`}>{children}</span>
}

function FeatureRow({ feature: f }: {feature: Feature}) {
  return <div className="feature-row"><span className={`feature-mark ${f.stage}`}>{f.stage === 'ready' ? <Check size={15}/> : <CircleDot size={15}/>}</span>
    <div className="feature-copy"><strong>{f.title}{f.kind === 'upgrade' && <small className="upgrade-label">UPGRADE</small>}</strong><p>{f.description}</p>
      {f.stage_detail && <p className="small-note">{f.stage_detail}</p>}</div>
    <div className="feature-meta"><Badge tone={f.stage}>{stageName[f.stage]}</Badge><small>{f.route_detail??routeName[f.route]}</small></div></div>
}

function FeaturePlan({ screen, expanded = false }: {screen: Screen; expanded?: boolean}) {
  return <details className="panel feature-plan" open={expanded || undefined}><summary><div><span className="eyebrow">SCREEN PLAN</span><h3>Everything planned for {screen.title.toLowerCase()}</h3></div><span className="feature-count">{screen.features.length} features <ChevronDown size={15}/></span></summary>
    <div className="feature-list">{screen.features.map(f => <FeatureRow key={f.id} feature={f}/>)}</div></details>
}

function HistoryPage({workspace:w,act,busy}: {workspace:Workspace;act:Action;busy:boolean}) {
  const display=useDisplay()
  const [rows,setRows]=useState<Snapshot[]>([]),[error,setError]=useState('')
  useEffect(() => {let active=true;api<{observations:Snapshot[]}>('history').then(r => {if(active){setRows(r.observations);setError('')}}).catch(() => {if(active)setError('Could not load recorded observations.')});return () => {active=false}},[w.snapshot.mower.id,w.snapshot.source,w.recording.count])
  return <><section className="panel recorder-toolbar"><div><h3>{w.mode === 'demo' ? 'Example recordings' : 'Mower recorder'}</h3><p>{w.mode === 'demo' ? 'Sample records are separate from real mower history.' : 'Records a cloud observation every 60 seconds while enabled. A failed read pauses recording.'}</p></div><div className="toolbar-actions"><button className="button secondary" disabled={busy} onClick={() => void act('record-once',{})}><CircleDot size={16}/>{w.mode === 'demo' ? 'Record an example' : 'Save observation'}</button>{w.mode === 'live' && <button className="button primary" disabled={busy} onClick={() => void act('recording',{enabled:!w.recording.active,interval_seconds:60})}>{w.recording.active ? <Pause size={16}/> : <Play size={16}/>}{w.recording.active ? 'Stop recording' : 'Start recording'}</button>}<a className="button secondary" href="/api/export" download><ArrowDownToLine size={16}/>Export latest 100</a>{w.access_role!=='phone'&&<a className="button secondary" href="/api/export/all" download><ArrowDownToLine size={16}/>Export complete history</a>}</div></section>{error && <div className="notice error">{error}</div>}<section className="panel"><div className="panel-heading"><div><span className="eyebrow">OBSERVATION HISTORY</span><h3>{w.recording.count} saved · latest 100 shown</h3></div><Badge>{w.mode === 'demo' ? 'Demo only' : 'Cloud source'}</Badge></div>{rows.length ? <div className="table-scroll"><table><thead><tr><th>Received on PC</th><th>Activity</th><th>State</th><th>Battery</th><th>Error</th><th>Source time</th></tr></thead><tbody>{rows.map((r,i) => <tr key={`${r.observed_at}-${i}`}><td>{display.date(r.observed_at)}</td><td>{title(r.status.activity)}</td><td>{title(r.status.state)}</td><td>{r.battery_percent === null ? 'Unknown' : `${r.battery_percent}%`}</td><td>{field(r.status.error_code)}</td><td>{field(r.source_timestamp)}</td></tr>)}</tbody></table></div> : <div className="empty-state"><Database size={30}/><h3>No observations recorded yet</h3><p>Save an observation to start a local history. No recorder runs until you request it.</p></div>}<p className="small-note">Position samples without their own timestamps cannot be treated as a verified cutting trace.</p></section>
  <Suspense fallback={<section className="panel">Loading saved charts...</section>}>
    <TelemetryHistory key={JSON.stringify([w.snapshot.source,w.snapshot.mower.id])} workspace={w}/>
  </Suspense>
  {w.access_role!=='phone'&&<DiagnosticsPanel workspace={w}/>}<ActivityPanel key={`${w.snapshot.source}-${w.snapshot.mower.id}`} workspace={w}/><JobHistory key={`jobs-${w.snapshot.source}-${w.snapshot.mower.id}`} workspace={w}/><MessageHistory key={w.snapshot.mower.id} workspace={w}/></>
}

function RecoveryPage({workspace:w,act,busy}: {workspace:Workspace;act:Action;busy:boolean}) {
  const s=w.snapshot
  return <><div className="two-column"><section className="panel"><span className="section-icon"><ShieldCheck size={25}/></span><h2>Understand the stop first</h2><p>“Manual action required” can describe several states. These are the values in the current observation.</p><dl className="definition-list"><dt>State</dt><dd>{title(s.status.state)}</dd><dt>Activity</dt><dd>{title(s.status.activity)}</dd><dt>Error code</dt><dd>{field(s.status.error_code)}</dd><dt>Cloud confirmability</dt><dd>{field(s.status.error_confirmable)}</dd><dt>Inactive reason</dt><dd>{title(s.status.inactive_reason)}</dd><dt>Planner restriction</dt><dd>{field(s.planner.restrictedReason)}</dd></dl>
    <NavLink className="text-link" to="/automations">Open recovery dry run <ArrowRight size={14}/></NavLink></section><ConfirmError workspace={w} act={act} busy={busy}/></div>
    {w.mode==='live' && <Suspense fallback={<section className="panel">Loading saved comparison…</section>}>
      <StopHistory key={s.mower.id} mowerId={s.mower.id}/>
      <StartRequirementsPanel key={`start-${s.mower.id}`} workspace={w}/>
      <RecoveryReference key={s.mower.id} mowerId={s.mower.id}/></Suspense>}
    {w.access_role!=='phone'&&<section className="panel"><h3>Preserve the current report</h3><p>Capture cloud status and messages before resetting or acknowledging a failure.</p><DiagnosticCapture workspace={w}/></section>}<FaultCatalogue/></>
}

function MowerPage({workspace:w,act,busy}: {workspace:Workspace;act:Action;busy:boolean}) {
  const s=w.snapshot
  return <div className="two-column"><section className="panel"><span className="section-icon"><Wrench size={25}/></span><h2>{s.mower.name}</h2><p>{s.mower.model}</p><h3 className="spaced">Advertised capabilities</h3><dl className="definition-list">{Object.entries(s.capabilities).map(([k,v]) => <div className="definition-pair" key={k}><dt>{k.replace(/([A-Z])/g,' $1').replace(/^./,c => c.toUpperCase())}</dt><dd>{v === true ? 'Advertised' : v === false ? 'Not advertised' : 'Unknown'}</dd></div>)}</dl><p className="small-note">A capability flag is not proof every operation works on this mower.</p></section><section className="panel"><span className="eyebrow">REPORTED SETTINGS & TOTALS</span><h3>Use what the mower actually returns</h3><dl className="definition-list">{Object.entries({...s.settings,...s.statistics}).slice(0,15).map(([k,v]) => <div className="definition-pair" key={k}><dt>{k.replace(/([A-Z])/g,' $1')}</dt><dd>{field(v)}</dd></div>)}</dl>{!Object.keys({...s.settings,...s.statistics}).length && <p>No settings or totals were reported.</p>}<p className="small-note">Advanced settings need their supported cloud or nearby controls.</p></section><Suspense fallback={<section className="panel">Loading health readings…</section>}><HealthPanel key={`${s.source}-${s.mower.id}`} workspace={w}/></Suspense><Suspense fallback={<section className="panel">Loading nearby settings…</section>}><NativeSettingsPanel key={`${s.source}-${s.mower.id}`} workspace={w} act={act} busy={busy}/></Suspense><MowerStatistics snapshot={s}/><BladeCounter key={`${s.source}-${s.mower.id}-${s.statistics.cuttingBladeUsageTime}`} workspace={w} act={act} busy={busy}/><MaintenancePanel key={`${s.source}-${s.mower.id}`} workspace={w}/><HeadlightSettings key={`${s.mower.id}-${JSON.stringify(s.settings.headlight)}`} workspace={w} act={act} busy={busy}/><GlobalHeightSettings key={`${s.mower.id}-${s.settings.cuttingHeight}`} workspace={w} act={act} busy={busy}/>
    <Suspense fallback={<section className="panel">Loading profiles…</section>}><MowingProfiles workspace={w} act={act} busy={busy}/></Suspense></div>
}

function PlannedPage({screen}: {screen:Screen}) {
  const Icon=icons[screens.indexOf(screen)]
  return <section className="panel planned-intro"><span className="section-icon"><Icon size={27}/></span><div><span className="eyebrow">PLANNED WORKSPACE</span><h2>{screen.description}</h2><p>{screen.id === 'firmware' ? 'The existing qualified update tools remain separate. Firmware installation is not exposed by this app yet.' : 'This screen collects the intended controls and the work needed to support them.'}</p></div></section>
}

function ScreenPage({screen,workspace:w,act,busy}: {screen:Screen;workspace:Workspace;act:Action;busy:boolean}) {
  const installationKey=`${w.snapshot.mower.id}:${w.installation_revision??''}`
  const content=screen.id==='firmware'?<Suspense fallback={<section className="panel">Loading firmware information…</section>}>
    <FirmwareJobsPanel key={`firmware-jobs-${w.snapshot.source}-${w.snapshot.mower.id}`} workspace={w}/>
    <FirmwareInventoryPanel key={`${w.snapshot.source}-${w.snapshot.mower.id}`} workspace={w}/>
    <FirmwarePreflightPanel key={`preflight-${w.snapshot.source}-${w.snapshot.mower.id}`} workspace={w}/></Suspense>:
    screen.id==='automations' ? <Suspense fallback={<section className="panel">Loading automations…</section>}>
    <AutomationActivity key={`${w.snapshot.source}:${w.snapshot.mower.id}`} workspace={w}/>
    <WeatherRulesPanel key={`weather:${w.snapshot.mower.id}`} workspace={w}/>
    <RecoveryDryRun key={`${w.snapshot.source}:${w.snapshot.mower.id}`} workspace={w}/></Suspense> :
    screen.id === 'overview' ? <Overview key={installationKey} workspace={w} act={act} busy={busy}/> : screen.id === 'connections' ? <Connections workspace={w} act={act} busy={busy}/> : screen.id === 'history' ? <HistoryPage workspace={w} act={act} busy={busy}/> : screen.id === 'schedule' ? <SchedulePage key={installationKey} workspace={w} act={act} busy={busy}/> : screen.id === 'recovery' ? <RecoveryPage workspace={w} act={act} busy={busy}/> : screen.id === 'mower' ? <MowerPage key={w.snapshot.mower.id} workspace={w} act={act} busy={busy}/> : screen.id === 'settings' ? <><PreferencesPanel/><Suspense fallback={<section className="panel">Loading security readings...</section>}><SecurityPanel key={`${w.snapshot.source}-${w.snapshot.mower.id}`} workspace={w}/></Suspense>{w.access_role!=='phone'&&<><HistoryPrivacy key={`${w.snapshot.source}-${w.snapshot.mower.id}`} workspace={w}/><DataTools workspace={w}/></>}<Suspense fallback={null}><PhoneAccessPanel workspace={w}/></Suspense><HelpPanel/></> : <PlannedPage screen={screen}/>
  return <>{content}{screen.id === 'settings' ? <><div className="section-title"><h2>Complete feature list</h2><p>Targets grouped by screen. “Available” means implemented here; live cloud use still needs your account connection.</p></div>{screens.map(s => <FeaturePlan key={s.id} screen={s} expanded/>)}</> : screen.id==='overview'?null:<FeaturePlan screen={screen} expanded={['firmware','automations'].includes(screen.id)}/>}</>
}

function AppShell() {
  const display=useDisplay(),time=(v:string|null)=>display.date(v,true)
  const [workspace,setWorkspace]=useState<Workspace|null>(null),[error,setError]=useState(''),[busy,setBusy]=useState(false),[navOpen,setNavOpen]=useState(false),[search,setSearch]=useState('')
  const location=useLocation(), current=screens.find(s => location.pathname === `/${s.id}`) ?? screens[0]
  const [serviceError,setServiceError]=useState('')
  const [checkedAt,setCheckedAt]=useState(Date.now)
  const workspaceGeneration=useRef(0)
  const load=useCallback(async () => {const generation=workspaceGeneration.current;try{const next=await api<Workspace>('workspace');if(generation===workspaceGeneration.current){setWorkspace(next);setServiceError('')}}catch{if(generation===workspaceGeneration.current)setServiceError('The PC service is unavailable. Any values still shown are from the last observation. No action was retried.')}},[])
  useEffect(() => {
    const poll=()=>{setCheckedAt(Date.now());void load()}
    const first=window.setTimeout(poll,0),id=window.setInterval(poll,10000)
    return () => {window.clearTimeout(first);window.clearInterval(id)}
  },[load])
  useEffect(()=>{if(workspace)ownerSession.sync(workspace)},[workspace])
  const act:Action=async (endpoint,body) => {
    workspaceGeneration.current++;setBusy(true);setError('')
    const request=endpoint==='native-settings/operator-setting'?(body as {request_id:string;pin:string|null;remember_pin:boolean}):null
    try{
      if(endpoint==='native-settings/operator-pin/forget')ownerSession.forget()
      if(request&&workspace)body={...request,pin:ownerSession.begin(workspace,'setting',request.request_id,request.pin||'',request.remember_pin)}
      const next=await api<Workspace>(endpoint,body)
      if(request)ownerSession.setting(next,request.request_id)
      workspaceGeneration.current++;setWorkspace(previous=>previous?.access_role==='phone'?{...next,access_role:'phone',phone_device:previous.phone_device,phone_access:'enabled'}:next)
      return true
    }catch(e){
      if(request)ownerSession.failed(request.request_id)
      workspaceGeneration.current++;setError(e instanceof Error ? e.message : 'Request failed.');await load();return false
    }finally{setBusy(false)}
  }
  const query=search.trim().toLowerCase(), matches=screens.map(s => ({...s,features:s.features.filter(f => `${s.title} ${f.title} ${f.description}`.toLowerCase().includes(query))})).filter(s => s.features.length)
  const live=workspace?.mode==='live'?workspace.snapshot:null
  const observed=live?Date.parse(live.observed_at):0
  const stale=live && (serviceError || workspace?.status_refresh_failed || !Number.isFinite(observed) || checkedAt-observed>120000)
  const sourceAge=live?.source_timestamp?Math.max(checkedAt,observed)-live.source_timestamp:Infinity
  const sourceOld=sourceAge>180000 || sourceAge< -1000
  const alert=serviceError || error
  return <div className="app-shell">{navOpen && <button className="nav-backdrop" aria-label="Close navigation" onClick={() => setNavOpen(false)}/>}
    <aside className={`sidebar ${navOpen ? 'open' : ''}`}><NavLink to="/overview" className="brand" onClick={() => setNavOpen(false)}><span className="brand-symbol"><Leaf size={23}/></span><span>robo<span className="brand-light">mower</span></span></NavLink><span className="nav-label">WORKSPACE</span><nav aria-label="Main navigation">{screens.map(s => {const Icon=icons[s.id];return <NavLink key={s.id} to={`/${s.id}`} onClick={() => {setNavOpen(false);setSearch('')}}><Icon size={18}/><span>{s.title}</span>{s.id === 'recovery' && <i className="nav-dot"/>}</NavLink>})}{workspace?.access_role!=='phone'&&<NavLink to="/simulation" onClick={()=>{setNavOpen(false);setSearch('')}}><Workflow size={18}/><span>Simulator</span></NavLink>}</nav><div className="sidebar-footer"><Radio size={19}/><div><strong>PC companion</strong><small>PC service · cloud controls</small></div></div></aside>
    <div className="main-shell"><header className="topbar"><div className="breadcrumb"><button className="icon-button mobile-menu" aria-label="Open navigation" onClick={() => setNavOpen(!navOpen)}>{navOpen ? <X size={21}/> : <Menu size={21}/>}</button><strong>{current.title}</strong></div><label className="global-search"><Search size={16}/><input value={search} onChange={e => setSearch(e.target.value)} placeholder="Find a feature…" aria-label="Search feature plan"/>{search && <button onClick={() => setSearch('')} aria-label="Clear feature search"><X size={14}/></button>}</label><div className="topbar-end"><span className="bridge-label"><i className={`dot ${alert ? 'sand' : 'green'}`}/> PC service</span><button className={`icon-button ${busy ? 'spin' : ''}`} disabled={busy || !workspace} aria-label="Refresh observation" title="Refresh observation" onClick={() => void act('refresh',{})}><RefreshCw size={18}/></button><span className="avatar">RM</span>{workspace&&<NotificationBell key={`${workspace.snapshot.source}-${workspace.snapshot.mower.id}`} workspace={workspace}/>}</div></header>
    <main id="main-content" className={current.id==='overview'&&!query?'overview-page':undefined}>
      {current.id==='overview'&&!query?<h1 className="sr-only">Overview</h1>:<div className="page-heading"><h1>{query?'Find a feature':current.title}</h1></div>}
      {alert && <div className="notice error" role="alert"><TriangleAlert size={19}/><span>{alert}</span><button className="icon-button" onClick={() => setError('')} aria-label="Dismiss error"><X size={17}/></button></div>}{workspace?.recording.error && <div className="notice error" role="alert"><TriangleAlert size={19}/>{workspace.recording.error}</div>}
      {stale && <div className="notice error" role="alert">Mower status is stale. Showing the last cloud observation. Automatic updates will retry.</div>}
      {live&&!stale&&sourceOld&&<div className="notice" role="status">{live.source_timestamp&&Number.isFinite(new Date(live.source_timestamp).getTime())?`Last mower report dated ${time(new Date(live.source_timestamp).toISOString())}.`:'Mower report time unavailable.'} Current state unconfirmed. <NavLink to="/recovery">Check Wi-Fi history</NavLink></div>}
      {live&&!sourceOld&&!stale&&workspace?.return_notices?.map(note=><div className="notice error" key={note} role="alert"><TriangleAlert size={18}/>{note} <NavLink to="/recovery">Review recovery</NavLink></div>)}
      {!!live?.status.error_code && <div className="notice error" role={stale||sourceOld||!live.connected?'status':'alert'}><TriangleAlert size={19}/>{(stale||sourceOld||!live.connected)&&'Last report · current fault unconfirmed · '}{faultName(live.status.error_code)} (code {live.status.error_code}) · {live.work_areas.find(a=>a.workAreaId===live.status.work_area_id)?.name??'Area unknown'}</div>}
      {workspace && <div className={`source-banner ${workspace.mode}`}><span><Info size={17}/><strong>{workspace.mode === 'demo' ? 'EXAMPLE WORKSPACE' : 'CLOUD OBSERVATIONS'}</strong>{workspace.mode === 'demo' ? 'Synthetic data. No mower is connected.' : `Last received ${time(workspace.snapshot.observed_at)} · ${age(workspace.snapshot.observed_at)}`}</span>{workspace.mode === 'demo' ? <NavLink to="/connections">Connect your mower <ArrowRight size={15}/></NavLink> : <Badge tone={workspace.recording.active ? 'ready' : ''}>{workspace.recording.active ? 'Recording' : 'Automatic cloud updates (45s)'}</Badge>}</div>}
      {!workspace ? <div className="panel empty-state"><Radio size={30}/><h2>Connecting to the PC service</h2><p>{error ? 'Start the service with app/start.ps1, then refresh this page.' : 'Loading your workspace…'}</p><button className="button secondary" onClick={() => void load()}>Try loading again</button></div> : query ? <div>{matches.length ? matches.map(s => <FeaturePlan key={s.id} screen={s} expanded/>) : <div className="panel empty-state"><Search size={28}/><h3>No matching features</h3><p>Try PIN, path, satellite or schedule.</p></div>}</div> : <Routes><Route path="/lawn" element={<Navigate to="/overview?tools=map" replace/>}/><Route path="/terrain" element={<Navigate to="/overview?layer=terrain" replace/>}/><Route path="/coverage" element={<Navigate to="/overview?layer=coverage" replace/>}/>{screens.map(s => <Route key={s.id} path={`/${s.id}`} element={<ScreenPage screen={s} workspace={workspace} act={act} busy={busy}/>}/>)}<Route path="*" element={<Navigate to="/overview" replace/>}/></Routes>}
      <footer className="page-footer"><Leaf size={15}/><span>RoboMower</span><NavLink to="/settings"><FileText size={14}/>Full feature plan</NavLink></footer>
    </main></div></div>
}

export default function RoboApp() {return <HashRouter><Routes><Route path="/simulation" element={<Suspense fallback={<p>Opening the local simulator…</p>}><Simulation/></Suspense>}/><Route path="*" element={<PreferencesProvider><AppShell/></PreferencesProvider>}/></Routes></HashRouter>}
