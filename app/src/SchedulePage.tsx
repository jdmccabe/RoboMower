import {lazy,Suspense,useState} from 'react'
import {Copy, Plus, Trash2} from 'lucide-react'
import {CalendarView} from './CalendarView'
import {CommandPanel, CommandResult} from './CommandPanel'
import type {Action} from './CommandPanel'
import {DetailHeading} from './CloudDetails'
import {ScheduleExceptionPanel} from './ScheduleExceptionPanel'
import {ScheduleEventsPanel} from './ScheduleEventsPanel'
import {WEEKDAYS as days} from './calendar'
import type {CalendarWindow as Task} from './calendar'
import {useDetail} from './useDetail'
import type {Detail} from './useDetail'
import type {Workspace} from './types'
import './editors.css'

type Calendar={tasks:Task[];area_id:number|null;clock:'mower_local'}
const clock=(minutes:number)=>`${String(Math.floor(minutes/60)).padStart(2,'0')}:${String(minutes%60).padStart(2,'0')}`
const MowingTimeSuggestion=lazy(()=>import('./MowingTimeSuggestion').then(module=>({default:module.MowingTimeSuggestion})))
const GrowthSchedule=lazy(()=>import('./GrowthSchedule'))

function CalendarEditor({document:d,workspace:w,act,busy}:{document:Detail<Calendar>;workspace:Workspace;act:Action;busy:boolean}) {
  const [tasks,setTasks]=useState(()=>d.data.tasks.map(t=>({...t})))
  const [suggestionOpened,setSuggestionOpened]=useState(false)
  const [growthOpened,setGrowthOpened]=useState(false)
  const changed=JSON.stringify(tasks)!==JSON.stringify(d.data.tasks)
  function patch(index:number,fields:Partial<Task>) {setTasks(rows=>rows.map((row,i)=>i===index?{...row,...fields}:row))}
  function add() {setTasks(rows=>[...rows,{start:480,duration:120,...Object.fromEntries(days.map(day=>[day,day==='monday'])),...(d.data.area_id===null?{}:{workAreaId:d.data.area_id})} as Task])}
  return <div className="calendar-editor">
    <details onToggle={event=>{if(event.currentTarget.open)setSuggestionOpened(true)}}>
      <summary>Recommended mowing time</summary>
      {suggestionOpened&&<Suspense fallback={<p>Loading the mowing-time preview…</p>}><MowingTimeSuggestion snapshot={w.snapshot} areaId={d.data.area_id} draft={tasks} busy={busy||w.read_only}
        onAdd={windows=>setTasks(rows=>[...rows,...windows])}/></Suspense>}
    </details>
    <details onToggle={event=>{if(event.currentTarget.open)setGrowthOpened(true)}}>
      <summary>Growth adjustment</summary>
      {growthOpened&&<Suspense fallback={<p>Loading the growth profile…</p>}><GrowthSchedule mowerId={w.snapshot.mower.id}
        areaId={d.data.area_id} draft={tasks} busy={busy||w.read_only} onReplace={setTasks}/></Suspense>}
    </details>
    <form aria-label="Schedule editor" onSubmit={event=>{event.preventDefault();void act('commands',{request_id:crypto.randomUUID(),expected_mower_id:w.snapshot.mower.id,kind:'SetCalendar',params:{tasks,area_id:d.data.area_id,expected_fingerprint:d.fingerprint}})}}>
    {tasks.map((task,i)=><fieldset className="schedule-task" key={i}><legend>Window {i+1}</legend><div className="editor-fields">
      <label>Start<input aria-label={`Window ${i+1} start`} type="time" required value={clock(task.start)} onChange={event=>{const [h,m]=event.target.value.split(':').map(Number);patch(i,{start:h*60+m})}}/></label>
      <label>Duration (minutes)<input aria-label={`Window ${i+1} duration`} type="number" min="1" max="1440" step="1" required value={task.duration} onChange={event=>patch(i,{duration:event.target.valueAsNumber})}/></label>
      <button className="button secondary" type="button" aria-label={`Copy window ${i+1}`} disabled={busy||tasks.length>=64} onClick={()=>setTasks(rows=>[...rows,{...task}])}><Copy size={14}/>Copy</button>
      <button className="button secondary" type="button" aria-label={`Remove window ${i+1}`} disabled={busy} onClick={()=>setTasks(rows=>rows.filter((_,n)=>n!==i))}><Trash2 size={14}/>Remove</button>
    </div><div className="weekday-options">{days.map(day=><label key={day}><input type="checkbox" aria-label={`Window ${i+1} ${day}`} checked={task[day]} onChange={event=>patch(i,{[day]:event.target.checked})}/>{day.slice(0,3)}</label>)}
      <button type="button" onClick={()=>patch(i,Object.fromEntries(days.map(day=>[day,false])) as Partial<Task>)}>Disable window</button></div>
      {!days.some(day=>task[day])&&<p>Disabled: no days selected.</p>}
      {task.start+task.duration>1440&&<p>This window continues into the following day.</p>}
    </fieldset>)}
    {!tasks.length&&<p>No scheduled work in this scope. Saving will remove its existing schedule.</p>}
    <button type="button" className="button secondary" disabled={busy||tasks.length>=64} onClick={add}><Plus size={14}/>Add window</button>
    <div className="editor-save"><p>{changed?`Unsaved draft: ${d.data.tasks.length} reported windows → ${tasks.length} proposed windows.`:'No unsaved changes.'} Only the selected scope is replaced.</p>
      <button className="button primary" disabled={busy||!changed}>Save schedule to mower</button></div>
    </form>
  </div>
}

export function SchedulePage({workspace:w,act,busy}:{workspace:Workspace;act:Action;busy:boolean}) {
  const areas=w.snapshot.capabilities.workAreas===true
  const [area,setArea]=useState<number|undefined>(areas?w.snapshot.work_areas[0]?.workAreaId:undefined)
  const enabled=w.mode==='live'&&(!areas||area!==undefined)
  const {result,busy:loading,error,download}=useDetail<Calendar>('calendar',w.snapshot.mower.id,enabled,area)
  const scopedResult=result?.mower_id===w.snapshot.mower.id && result.data.area_id===(area??null)?result:null
  return <><CalendarView snapshot={w.snapshot}/><section className="panel"><DetailHeading title="Edit recurring schedule" stamp={scopedResult?.observed_at} busy={loading||!enabled} download={download}/>
    {w.mode!=='live'?<p>Connect the account to edit the actual mower schedule.</p>:<>
      {areas&&<label className="editor-label">Work area<select aria-label="Schedule work area" value={area??''} disabled={busy||loading} onChange={event=>setArea(Number(event.target.value))}>{w.snapshot.work_areas.map(a=><option key={a.workAreaId} value={a.workAreaId}>{a.name}</option>)}</select></label>}
      <p>Times use the mower’s local clock. Saving replaces all windows for this area; other areas are retained. Changes in Automower Connect are checked before submission.</p>
      {error&&<div className="notice error" role="alert">{error}</div>}
      {scopedResult?<CalendarEditor key={`${area}-${scopedResult.fingerprint}`} document={scopedResult} workspace={w} act={act} busy={busy||loading}/>:<p>{loading?'Reading the selected schedule…':'No editable schedule is loaded.'}</p>}
      <CommandResult workspace={w} act={act} busy={busy}/><p className="small-note">Refresh after saving to load the reported result. Refreshing or changing area discards the local draft.</p>
    </>}
  </section><ScheduleExceptionPanel workspace={w} act={act} busy={busy}/><ScheduleEventsPanel workspace={w} act={act} busy={busy}/>
  <section className="panel"><h3>One-off mowing or parking</h3><CommandPanel workspace={w} act={act} busy={busy}/></section></>
}
