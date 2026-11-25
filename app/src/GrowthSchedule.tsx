import {useEffect,useState} from 'react'
import {api} from './api'
import {WEEKDAYS} from './calendar'
import type {CalendarWindow} from './calendar'
import {useDisplay} from './preferenceContext'

type Grass='cool'|'warm'
type Point={latitude:number;longitude:number}
type Settings=Point&{turf_type:Grass;minimum_percent:number}
type Profile=Settings&{tasks:CalendarWindow[];saved_at:string}
type ProfileDocument={mower_id:string;area_id:number|null;revision:number;profile:Profile|null;forecast_point?:Point|null}
type Preview={mower_id:string;area_id:number|null;revision:number;tasks:CalendarWindow[];checked_at:string;
  growth_percent:number;applied_percent:number;reference_minutes:number;proposed_minutes:number;
  days:{date:string;temperature_c:number;growth_percent:number}[]}
type Fields={latitude:string;longitude:string;turf_type:Grass|'';minimum_percent:string}
type Props={mowerId:string;areaId:number|null;draft:CalendarWindow[];busy:boolean;onReplace:(tasks:CalendarWindow[])=>void}

function fieldsFor(document:ProfileDocument|null):Fields {
  const profile=document?.profile,point=profile??document?.forecast_point
  return {latitude:point?String(point.latitude):'',longitude:point?String(point.longitude):'',
    turf_type:profile?.turf_type??'',minimum_percent:profile?String(profile.minimum_percent):''}
}

function review(fields:Fields):Settings|null {
  const {turf_type}=fields
  if (!turf_type||!fields.latitude.trim()||!fields.longitude.trim()||!fields.minimum_percent.trim()) return null
  const latitude=Number(fields.latitude),longitude=Number(fields.longitude),minimum_percent=Number(fields.minimum_percent)
  if (Math.abs(latitude)>90||Math.abs(longitude)>180||Number(latitude.toFixed(2))!==latitude||
      Number(longitude.toFixed(2))!==longitude||!Number.isInteger(minimum_percent)||minimum_percent<0||minimum_percent>100) return null
  return {latitude,longitude,turf_type,minimum_percent}
}

function weeklyMinutes(tasks:CalendarWindow[]) {
  return tasks.reduce((total,task)=>total+task.duration*WEEKDAYS.filter(day=>task[day]).length,0)
}

function PeakPreview({result}:{result:Preview}) {
  const display=useDisplay()
  const first=result.days[0],last=result.days[result.days.length-1]
  return <div className="command-result">
    <strong>Forecast growth adjustment</strong>
    <p>{first.date} to {last.date} (UTC). Temperature-based growth potential is {result.growth_percent}%. The proposed windows use {result.applied_percent}% of their peak duration.</p>
    <p>{result.reference_minutes} min at peak growth → {result.proposed_minutes} min proposed per week.</p>
    {!result.proposed_minutes&&<p>This proposal disables all windows in this scope until you save a different schedule.</p>}
    <ul className="condition-list" aria-label="Proposed growth-adjusted windows">
      {result.tasks.map((task,index)=>{
        const days=WEEKDAYS.filter(day=>task[day]).map(day=>day.slice(0,3)).join(', ')
        const start=`${String(Math.floor(task.start/60)).padStart(2,'0')}:${String(task.start%60).padStart(2,'0')}`
        return <li key={index}>Window {index+1} · {days?`${days} · ${start} · ${task.duration} min`:'Disabled'}</li>
      })}
    </ul>
    <details><summary>Daily forecast inputs</summary><ul className="condition-list">
      {result.days.map(day=><li key={day.date}>{day.date} · {day.temperature_c} °C · {day.growth_percent}% growth potential</li>)}
    </ul></details>
    <p className="small-note">Forecast checked {display.date(result.checked_at)}.</p>
  </div>
}

export default function GrowthSchedule({mowerId,areaId,draft,busy,onReplace}:Props) {
  const display=useDisplay()
  const [document,setDocument]=useState<ProfileDocument|null>(null)
  const [fields,setFields]=useState<Fields>(()=>fieldsFor(null))
  const [replacePeak,setReplacePeak]=useState(false)
  const [preview,setPreview]=useState<{result:Preview;against:CalendarWindow[]}|null>(null)
  const [pending,setPending]=useState(false)
  const [error,setError]=useState('')
  const [message,setMessage]=useState('')
  const [reload,setReload]=useState(0)

  useEffect(()=>{
    let active=true
    const query=new URLSearchParams({expected_mower_id:mowerId})
    if (areaId!==null) query.set('area_id',String(areaId))
    void api<ProfileDocument>(`growth-profile?${query}`).then(result=>{
      if (result.mower_id!==mowerId||result.area_id!==areaId) throw new Error('The schedule selection changed. Reopen the growth profile.')
      if (active) {setDocument(result);setFields(fieldsFor(result))}
    }).catch(cause=>{if (active) setError(cause instanceof Error?cause.message:'Could not load the growth profile.')})
    return()=>{active=false}
  },[mowerId,areaId,reload])

  const settings=review(fields),profile=document?.profile
  const capture=!profile||replacePeak
  const changed=JSON.stringify(fields)!==JSON.stringify(fieldsFor(document))
  const draftMinutes=weeklyMinutes(draft)
  const usableDraft=draftMinutes>0&&draft.length<=64&&draft.every(task=>Number.isInteger(task.start)&&task.start>=0&&task.start<1440&&
    Number.isInteger(task.duration)&&task.duration>=1&&task.duration<=1440)
  const blocked=busy||pending
  const canSave=!!document&&!!settings&&(changed||capture)&&(!capture||usableDraft)&&!blocked
  const canPreview=!!profile&&!changed&&!replacePeak&&!blocked

  function edit(values:Partial<Fields>) {
    setFields(previous=>({...previous,...values}));setPreview(null);setMessage('')
  }

  async function submit(checkOnly:boolean) {
    if (!document||!settings||!(checkOnly?canPreview:canSave)) return
    setPending(true);setError('');setMessage('');setPreview(null)
    const target={expected_mower_id:mowerId,area_id:areaId,expected_revision:document.revision}
    try {
      if (checkOnly) {
        const result=await api<Preview>('growth-preview',target)
        if (result.mower_id!==mowerId||result.area_id!==areaId||result.revision!==document.revision) {
          throw new Error('The profile changed during the forecast check. Reload it before previewing.')
        }
        setPreview({result,against:draft})
      } else {
        const result=await api<ProfileDocument>('growth-profile',{...target,...settings,tasks:capture?draft:null})
        if (result.mower_id!==mowerId||result.area_id!==areaId||!result.profile) throw new Error('The schedule selection changed while saving.')
        setDocument(result);setFields(fieldsFor(result));setReplacePeak(false)
        setMessage('Growth profile saved on this PC.')
      }
    } catch(cause) {
      setError(cause instanceof Error?cause.message:'Could not complete the growth adjustment request.')
    } finally {setPending(false)}
  }

  function stage(tasks:CalendarWindow[],notice:string) {
    onReplace(tasks);setPreview(null);setError('');setMessage(notice)
  }

  function stagePreview() {
    if (!preview||preview.against!==draft||!canPreview) return
    if (preview.result.days[0].date!==new Date().toISOString().slice(0,10)) {
      setPreview(null);setError('The forecast date changed. Check the forecast again.');return
    }
    stage(preview.result.tasks,'Growth adjustment added to the schedule draft. Review and save the schedule below.')
  }

  return <section className="schedule-suggestion growth-schedule" aria-label="Growth adjustment">
    <p>Save your peak-growth schedule for this area. The forecast shortens its windows according to the grass type and minimum duration you choose. Start times and weekdays come from the peak schedule.</p>
    <p className="small-note">The estimate uses forecast air temperature. Check actual growth and local conditions before saving a recurring schedule. <a href="https://paceturf.org/guidelines/growth-potential/" target="_blank" rel="noreferrer">PACE Turf model</a></p>
    {!document&&!error&&<p role="status">Loading growth profile…</p>}
    {document&&<form aria-label="Growth profile" onSubmit={event=>{event.preventDefault();void submit(false)}}>
      <fieldset disabled={blocked} className="editor-fields growth-fields">
        <label>Grass type<select required value={fields.turf_type} onChange={event=>edit({turf_type:event.target.value as Fields['turf_type']})}>
          <option value="">Choose grass type</option><option value="cool">Cool-season grass</option><option value="warm">Warm-season grass</option>
        </select></label>
        <label>Minimum window duration (%)<input required type="number" min="0" max="100" step="1" value={fields.minimum_percent} onChange={event=>edit({minimum_percent:event.target.value})}/></label>
        <label>Forecast latitude<input required type="number" min="-90" max="90" step="0.01" value={fields.latitude} onChange={event=>edit({latitude:event.target.value})}/></label>
        <label>Forecast longitude<input required type="number" min="-180" max="180" step="0.01" value={fields.longitude} onChange={event=>edit({longitude:event.target.value})}/></label>
      </fieldset>
      <p className="small-note">Open-Meteo receives the forecast point when you preview. Enter up to two decimal places. <a href="https://open-meteo.com/" target="_blank" rel="noreferrer">Forecast data by Open-Meteo</a> (<a href="https://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noreferrer">CC BY 4.0</a>).</p>
      {profile&&<div className="weekday-options"><label><input type="checkbox" disabled={blocked} checked={replacePeak} onChange={event=>{setReplacePeak(event.target.checked);setPreview(null);setMessage('')}}/>Replace peak schedule with current draft</label></div>}
      {capture?<p>{usableDraft?`Saving uses the current draft’s ${draftMinutes} min per week as the peak-growth schedule.`:'Add at least one valid, active schedule window to save a peak-growth reference.'}</p>:
        <p>Saved peak schedule: {weeklyMinutes(profile.tasks)} min per week. Profile saved {display.date(profile.saved_at)}.</p>}
      <div className="toolbar-actions">
        <button className="button secondary" disabled={!canSave}>Save growth profile</button>
        {profile&&<button className="button secondary" type="button" disabled={!canPreview} onClick={()=>void submit(true)}>Preview growth adjustment</button>}
        {profile&&<button className="button secondary" type="button" disabled={blocked} onClick={()=>stage(profile.tasks,'Peak schedule restored in the draft. Review and save the schedule below.')}>Restore peak schedule in draft</button>}
      </div>
    </form>}
    {pending&&<p role="status">Working on the growth profile…</p>}
    {error&&<div className="notice error" role="alert">{error}
      <button className="button secondary spaced" type="button" disabled={blocked} onClick={()=>{
        setDocument(null);setReplacePeak(false);setPreview(null);setError('');setMessage('');setReload(value=>value+1)
      }}>Reload growth profile</button>
    </div>}
    {message&&<p role="status">{message}</p>}
    {preview&&<>
      <PeakPreview result={preview.result}/>
      {preview.against!==draft&&<p>The schedule draft changed. Check the forecast again to review an adjustment for this draft.</p>}
      <button type="button" className="button secondary" disabled={preview.against!==draft||!canPreview} onClick={stagePreview}>Use adjustment in schedule draft</button>
    </>}
  </section>
}
