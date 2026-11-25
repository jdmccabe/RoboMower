import {useEffect,useRef,useState} from 'react'
import {NavLink} from 'react-router-dom'
import {api} from './api'
import {useDisplay} from './preferenceContext'
import type {Workspace} from './types'

type WeatherRule = {
  latitude:number;longitude:number;rain_mm:number;frost_c:number;dry_minutes:number
  enabled:boolean;rain_enabled:boolean;frost_enabled:boolean
}
type NumericField='latitude'|'longitude'|'rain_mm'|'frost_c'|'dry_minutes'
type Draft=Omit<WeatherRule,NumericField>&Record<NumericField,string>
type Assessment={forecast?:{start_at:string;end_at:string;rain_mm:number|null;low_c:number|null};
  triggers?:('rain'|'frost')[];hold_until?:string|null;message?:string;checked_at:string}
type WeatherCheck=Assessment&{status:'checking'|'clear'|'queued'|'blocked'|'unavailable';start_at?:string;trigger_message?:string}
type WeatherDocument={mower_id:string;status:'ready';revision:number;rule:WeatherRule|null;last_check:WeatherCheck|null;check_error?:string|null}
type Edit={revision:number;draft:Draft}
const endpoint='weather-rule'
const labels={checking:'Checking forecast',clear:'Clear',queued:'Hold queued',blocked:'Hold skipped',unavailable:'Forecast unavailable'}
const defaults:Draft={latitude:'',longitude:'',rain_mm:'0.2',frost_c:'5',dry_minutes:'15',
  enabled:false,rain_enabled:true,frost_enabled:true}
const numericFields:NumericField[]=['latitude','longitude','rain_mm','frost_c','dry_minutes']

function editFor(document:WeatherDocument):Edit {
  const draft={...defaults}
  if (document.rule) {
    for (const field of numericFields) draft[field]=String(document.rule[field])
    draft.enabled=document.rule.enabled
    draft.rain_enabled=document.rule.rain_enabled
    draft.frost_enabled=document.rule.frost_enabled
  }
  return {revision:document.revision,draft}
}

function reviewRule(draft:Draft):WeatherRule|null {
  if (numericFields.some(field=>!draft[field].trim())) return null
  const latitude=Number(draft.latitude),longitude=Number(draft.longitude),rain_mm=Number(draft.rain_mm)
  const frost_c=Number(draft.frost_c),dry_minutes=Number(draft.dry_minutes)
  if (![latitude,longitude,rain_mm,frost_c,dry_minutes].every(Number.isFinite) ||
      Math.abs(latitude)>90||Math.abs(longitude)>180||
      Number(latitude.toFixed(2))!==latitude||Number(longitude.toFixed(2))!==longitude||
      rain_mm<0.1||rain_mm>50||frost_c< -15||frost_c>10||!Number.isInteger(dry_minutes)||dry_minutes<0||dry_minutes>180||
      (draft.enabled&&!draft.rain_enabled&&!draft.frost_enabled)) return null
  return {...draft,latitude,longitude,rain_mm,frost_c,dry_minutes}
}

function ForecastSummary({assessment}:{assessment:Assessment}) {
  const display=useDisplay()
  const forecast=assessment.forecast
  return <>
    {forecast&&<p>{display.date(forecast.start_at)} to {display.date(forecast.end_at)}.
      {forecast.rain_mm!==null&&` Rain and showers ${forecast.rain_mm} mm.`}
      {forecast.low_c!==null&&` Low air temperature ${forecast.low_c} °C.`}</p>}
    {assessment.message&&<p>{assessment.message}</p>}
    <p className="small-note">Forecast checked {display.date(assessment.checked_at)}.</p>
  </>
}

function WeatherRuleEditor({workspace:w}:{workspace:Workspace}) {
  const display=useDisplay()
  const mowerId=w.snapshot.mower.id
  const [document,setDocument]=useState<WeatherDocument|null>(null)
  const [edit,setEdit]=useState<Edit|null>(null)
  const [preview,setPreview]=useState<Assessment|null>(null)
  const [error,setError]=useState('')
  const [readError,setReadError]=useState('')
  const [message,setMessage]=useState('')
  const [busy,setBusy]=useState(false)
  const writing=useRef(false)
  const generation=useRef(0)

  useEffect(()=>{
    let active=true
    let reading=false
    async function load() {
      if (reading||writing.current) return
      reading=true
      const sequence=++generation.current
      try {
        const data=await api<WeatherDocument>(`${endpoint}?expected_mower_id=${encodeURIComponent(mowerId)}`)
        if (data.status!=='ready'||data.mower_id!==mowerId) throw new Error('The mower selection changed. Reload its rule.')
        if (active&&generation.current===sequence) {
          setDocument(data)
          setEdit(current=>current??editFor(data))
          setReadError('')
        }
      } catch (cause) {
        if (active&&generation.current===sequence) {
          setReadError(cause instanceof Error?cause.message:'Could not load the weather rule.')
        }
      } finally {reading=false}
    }
    void load()
    const timer=window.setInterval(()=>void load(),10_000)
    return()=>{active=false;window.clearInterval(timer)}
  },[mowerId])

  const reviewed=edit?reviewRule(edit.draft):null
  const changed=!!document&&!!edit&&document.revision!==edit.revision
  function update(patch:Partial<Draft>) {
    if (!edit) return
    setEdit({...edit,draft:{...edit.draft,...patch}})
    setPreview(null)
    setMessage('')
  }

  async function submit(checkOnly:boolean) {
    if (!edit||!reviewed||changed||w.read_only||writing.current) return
    writing.current=true
    generation.current++
    setBusy(true);setError('');setMessage('')
    const body={...reviewed,expected_mower_id:mowerId,expected_revision:edit.revision}
    try {
      if (checkOnly) {
        const result=await api<Assessment&{mower_id:string}>(`${endpoint}/preview`,body)
        if (result.mower_id!==mowerId) throw new Error('The mower selection changed during the forecast check.')
        setPreview(result)
      } else {
        const result=await api<WeatherDocument>(endpoint,body)
        if (result.status!=='ready'||result.mower_id!==mowerId) throw new Error('The mower selection changed while saving the rule.')
        setDocument(result);setEdit(editFor(result))
        setMessage(result.rule?.enabled?'Weather rule saved and enabled.':'Weather rule saved and disabled.')
      }
    } catch (cause) {
      setError(cause instanceof Error?cause.message:'Could not complete the weather rule request.')
    } finally {
      writing.current=false
      setBusy(false)
    }
  }

  const last=document?.last_check
  return <>
    <p>When enabled, the PC checks the forecast every 15 minutes. A timed hold ends after the forecast hour, plus your drying time for rain.</p>
    {readError&&<p role="alert">{readError}</p>}
    {document?.check_error&&<p role="alert">{document.check_error}</p>}
    {edit&&<form className="command-options" aria-label="Rain and frost rule" onSubmit={event=>{event.preventDefault();void submit(false)}}>
      <fieldset disabled={busy} className="editor-fields weather-rule-fields">
        <label>Forecast latitude<input type="number" min="-90" max="90" step="0.01" required value={edit.draft.latitude} onChange={event=>update({latitude:event.target.value})}/></label>
        <label>Forecast longitude<input type="number" min="-180" max="180" step="0.01" required value={edit.draft.longitude} onChange={event=>update({longitude:event.target.value})}/></label>
        <label>Rain threshold (mm)<input type="number" min="0.1" max="50" step="any" required value={edit.draft.rain_mm} onChange={event=>update({rain_mm:event.target.value})}/></label>
        <label>Frost threshold (°C)<input type="number" min="-15" max="10" step="any" required value={edit.draft.frost_c} onChange={event=>update({frost_c:event.target.value})}/></label>
        <label>Drying time after rain (minutes)<input type="number" min="0" max="180" step="1" required value={edit.draft.dry_minutes} onChange={event=>update({dry_minutes:event.target.value})}/></label>
      </fieldset>
      <div className="toolbar-actions weather-options">
        <label><input type="checkbox" checked={edit.draft.rain_enabled} disabled={busy} onChange={event=>update({rain_enabled:event.target.checked})}/>Park for rain</label>
        <label><input type="checkbox" checked={edit.draft.frost_enabled} disabled={busy} onChange={event=>update({frost_enabled:event.target.checked})}/>Park for frost</label>
        <label><input type="checkbox" checked={edit.draft.enabled} disabled={busy} onChange={event=>update({enabled:event.target.checked})}/>Enable automatic parking</label>
      </div>
      <p>Enter a forecast point with up to two decimal places. Open-Meteo receives these coordinates for forecast checks. <a href="https://open-meteo.com/" target="_blank" rel="noreferrer">Forecast data by Open-Meteo</a> (<a href="https://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noreferrer">CC BY 4.0</a>).</p>
      {changed&&<p role="alert">This rule changed in another window. Load the saved rule before editing it.</p>}
      <div className="toolbar-actions">
        <button type="button" className="button secondary" disabled={!reviewed||changed||busy||w.read_only} onClick={()=>void submit(true)}>Check forecast</button>
        <button className="button primary" disabled={!reviewed||changed||busy||w.read_only}>Save weather rule</button>
        {changed&&document&&<button type="button" className="button secondary" onClick={()=>{setEdit(editFor(document));setPreview(null);setError('')}}>Load saved rule</button>}
      </div>
    </form>}
    {error&&<p role="alert">{error}</p>}
    {message&&<p role="status">{message}</p>}
    {preview&&<div className="command-result" role="status" aria-label="Forecast preview">
      <strong>Forecast preview</strong>
      <ForecastSummary assessment={preview}/>
      {preview.hold_until&&<p>Proposed hold until {display.date(preview.hold_until)}.</p>}
    </div>}
    {last&&<div className="command-result" aria-label="Last weather check">
      <strong>{labels[last.status]}</strong>
      {last.trigger_message&&<p>{last.trigger_message}</p>}
      <ForecastSummary assessment={last}/>
      {last.start_at&&<p>Scheduled for {display.date(last.start_at)}.</p>}
    </div>}
    <p className="small-note">Use <NavLink to="/schedule">Growth adjustment in Schedule &amp; jobs</NavLink> to preview a recurring schedule change. The mower’s built-in Weather Timer is in Automower Connect under Settings → Operation. <a href="https://us-support.husqvarna.com/en/automower/KA-70061" target="_blank" rel="noreferrer">Weather Timer guide</a></p>
  </>
}

export default function WeatherRulesPanel({workspace}:{workspace:Workspace}) {
  const [open,setOpen]=useState(false)
  if (workspace.mode!=='live') return null
  return <section className="panel schedule-exception" aria-label="Rain and frost">
    <details onToggle={event=>setOpen(event.currentTarget.open)}>
      <summary>Rain and frost rules</summary>
      {open&&<WeatherRuleEditor workspace={workspace}/>}
    </details>
  </section>
}
