import {useState} from 'react'
import {CommandResult} from './CommandPanel'
import type {Action} from './CommandPanel'
import {DetailHeading} from './CloudDetails'
import {useDetail} from './useDetail'
import type {Detail} from './useDetail'
import type {Workspace} from './types'
import './editors.css'

type Area={workAreaId:number;name?:string;type?:string;enabled?:boolean;cuttingHeight?:number;orientation?:number;orientationShift?:number;overlap?:number}
const areaFields=['name','enable','cuttingHeight','orientation','orientationShift'] as const
const fieldNames={name:'Name',enable:'Enabled',cuttingHeight:'Cutting height (%)',orientation:'Base direction (degrees)',orientationShift:'Direction rotation (degrees)'}
function AreaForm({document:d,workspace:w,act,busy,showEnableControl}:{document:Detail<Area>;workspace:Workspace;act:Action;busy:boolean;showEnableControl:boolean}) {
  const area=d.data
  const initial=Object.fromEntries(areaFields.map(k=>[k,k==='enable'?area.enabled:area[k]]))
  const [draft,setDraft]=useState<Record<string,unknown>>(initial)
  const changes=Object.fromEntries(areaFields.filter(k=>draft[k]!==initial[k]).map(k=>[k,draft[k]]))
  const expected=Object.fromEntries(Object.keys(changes).map(k=>[k,initial[k]]))
  return <form className="settings-editor" aria-label="Work-area settings editor" onSubmit={event=>{event.preventDefault();void act('commands',{request_id:crypto.randomUUID(),expected_mower_id:w.snapshot.mower.id,kind:'SetArea',params:{area_id:area.workAreaId,changes,expected,...(d.installation_revision?{expected_installation_revision:d.installation_revision}:{})}})}}>
    <div className="editor-fields">{areaFields.filter(k=>initial[k]!==undefined && (k!=='enable'||showEnableControl) && (!['orientation','orientationShift'].includes(k)||area.type==='SYSTEMATIC')).map(k=>k==='enable'?
      <label className="checkbox-field" key={k}><input aria-label="Area enabled" type="checkbox" checked={draft[k]===true} onChange={event=>setDraft(v=>({...v,[k]:event.target.checked}))}/>Area enabled</label>:
      <label key={k}>{fieldNames[k]}{k==='name'?<input aria-label="Area name" required maxLength={32} value={String(draft[k]??'')} onChange={event=>setDraft(v=>({...v,[k]:event.target.value}))}/>:
      <input aria-label={fieldNames[k]} type="number" required min="0" max={k==='cuttingHeight'?100:180} step={k==='cuttingHeight'?1:.1} value={typeof draft[k]==='number'?(draft[k] as number)/(k==='cuttingHeight'?1:10):''} onChange={event=>setDraft(v=>({...v,[k]:k==='cuttingHeight'?event.target.valueAsNumber:Math.round(event.target.valueAsNumber*10)}))}/>}</label>)}</div>
    <p>Pattern: {area.type?.toLowerCase()??'not reported'}. {typeof area.overlap==='number'?`Reported overlap: ${area.overlap} mm.`:''} Rotation 0° keeps parallel lines; 60° produces a triangle pattern and 90° a square pattern across passes.</p>
    <p className="small-note">Only changed fields are sent. Switching between random and systematic mowing, changing overlap and gradual height adjustment need nearby integration.</p>
    <button className="button primary" disabled={busy||!Object.keys(changes).length}>Save area settings</button>
  </form>
}

export function AreaSettings({workspace:w,act,busy,showEnableControl=true}:{workspace:Workspace;act:Action;busy:boolean;showEnableControl?:boolean}) {
  const [area,setArea]=useState(w.snapshot.work_areas[0]?.workAreaId)
  const enabled=w.mode==='live'&&w.snapshot.capabilities.workAreas===true&&area!==undefined
  const {result,busy:loading,error,download}=useDetail<Area>('work-area',w.snapshot.mower.id,enabled,area)
  if(w.snapshot.capabilities.workAreas!==true)return null
  return <section className="panel"><DetailHeading title="Work-area settings" stamp={result?.observed_at} busy={loading||!enabled} download={download}/>
    <label className="editor-label">Work area<select aria-label="Settings work area" disabled={!enabled||busy||loading} value={area??''} onChange={event=>setArea(Number(event.target.value))}>{w.snapshot.work_areas.map(a=><option key={a.workAreaId} value={a.workAreaId}>{a.name}</option>)}</select></label>
    {error&&<div className="notice error" role="alert">{error}</div>}
    {result?<AreaForm key={result.fingerprint} document={result} workspace={w} act={act} busy={busy||loading} showEnableControl={showEnableControl}/>:<p>{loading?'Reading current area settings…':'Connect the mower account to load editable settings.'}</p>}
    <CommandResult workspace={w} act={act} busy={busy}/>
  </section>
}

export function HeadlightSettings({workspace:w,act,busy}:{workspace:Workspace;act:Action;busy:boolean}) {
  const current=(w.snapshot.settings.headlight as {mode?:string}|undefined)?.mode
  const [mode,setMode]=useState(current??'ALWAYS_OFF')
  const modes={ALWAYS_ON:'Always on',ALWAYS_OFF:'Always off',EVENING_ONLY:'Evening only',EVENING_AND_NIGHT:'Evening and night'}
  if(w.snapshot.capabilities.headlights!==true)return null
  return <section className="panel"><h3>Headlights</h3><p>Reported mode: {current?(modes[current as keyof typeof modes]??current):'not reported'}.</p>
    <form className="settings-editor" onSubmit={event=>{event.preventDefault();void act('commands',{request_id:crypto.randomUUID(),expected_mower_id:w.snapshot.mower.id,kind:'SetHeadlight',params:{mode,expected_mode:current}})}}>
      <label>Lighting mode<select aria-label="Lighting mode" value={mode} onChange={event=>setMode(event.target.value)}>{Object.entries(modes).map(([key,label])=><option key={key} value={key}>{label}</option>)}</select></label>
      <button className="button primary" disabled={busy||w.mode!=='live'||!current||mode===current}>Save headlight mode</button>
    </form><CommandResult workspace={w} act={act} busy={busy}/></section>
}

export function GlobalHeightSettings({workspace:w,act,busy}:{workspace:Workspace;act:Action;busy:boolean}) {
  const current=w.snapshot.settings.cuttingHeight
  const [height,setHeight]=useState(typeof current==='number'?current:5)
  if(w.snapshot.capabilities.workAreas===true||typeof current!=='number')return null
  return <section className="panel"><h3>Global cutting height</h3><form className="settings-editor" onSubmit={event=>{event.preventDefault();void act('commands',{request_id:crypto.randomUUID(),expected_mower_id:w.snapshot.mower.id,kind:'SetGlobalHeight',params:{height,expected_height:current}})}}>
    <label>Height level (1–9)<input aria-label="Global height level" type="number" min="1" max="9" required value={height} onChange={event=>setHeight(event.target.valueAsNumber)}/></label>
    <p>Physical height in millimetres is not inferred from an uncalibrated level.</p><button className="button primary" disabled={busy||w.mode!=='live'||height===current}>Save height level</button>
  </form><CommandResult workspace={w} act={act} busy={busy}/></section>
}
