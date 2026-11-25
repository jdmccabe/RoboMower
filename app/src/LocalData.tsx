import {useEffect, useState} from 'react'
import {ArrowDownToLine, BookOpen, Plus, Trash2} from 'lucide-react'
import {api} from './api'
import type {Workspace} from './types'
import './editors.css'

type Entry={id:string;category:string;performed_on:string;note:string;due_on:string|null}
type Maintenance={source:string;mower_id:string;entries:Entry[]}
const categories={blades:'Blades',cleaning:'Cleaning',seal:'Chassis seal',battery:'Battery',service:'Service',other:'Other'}
function today(){const d=new Date();return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`}

export function MaintenancePanel({workspace:w}:{workspace:Workspace}) {
  const [entries,setEntries]=useState<Entry[]>([]),[error,setError]=useState(''),[busy,setBusy]=useState(false)
  const [id,setId]=useState(()=>crypto.randomUUID()),[category,setCategory]=useState('cleaning'),[performed,setPerformed]=useState(today),[note,setNote]=useState(''),[due,setDue]=useState('')
  useEffect(()=>{let active=true;void api<Maintenance>('maintenance').then(r=>{if(active&&r.mower_id===w.snapshot.mower.id&&r.source===w.snapshot.source)setEntries(r.entries)}).catch(()=>{if(active)setError('Could not load the local maintenance log.')});return()=>{active=false}},[w.snapshot.mower.id,w.snapshot.source])
  async function save(){setBusy(true);setError('');try{const r=await api<Maintenance>('maintenance',{id,category,performed_on:performed,note,due_on:due||null,expected_mower_id:w.snapshot.mower.id,expected_source:w.snapshot.source});setEntries(r.entries);setId(crypto.randomUUID());setNote('');setDue('')}catch(e){setError(e instanceof Error?e.message:'The record could not be saved.')}finally{setBusy(false)}}
  async function remove(entry:Entry){setBusy(true);setError('');try{const r=await api<Maintenance>(`maintenance/${entry.id}/remove`,{expected_mower_id:w.snapshot.mower.id,expected_source:w.snapshot.source});setEntries(r.entries)}catch(e){setError(e instanceof Error?e.message:'The record could not be removed.')}finally{setBusy(false)}}
  const overdue=entries.filter(e=>e.due_on&&e.due_on<=today())
  return <section className="panel"><div className="panel-heading"><div><span className="eyebrow">{w.mode==='demo'?'EXAMPLE LOG':'SAVED ON THIS PC'}</span><h3>Maintenance log</h3></div><span className="badge">{entries.length} records</span></div>
    {overdue.length>0&&<div className="notice">{overdue.length} maintenance reminder{overdue.length===1?' is':'s are'} due. These are your recorded due dates.</div>}
    {error&&<div className="notice error" role="alert">{error}</div>}
    <form className="settings-editor" aria-label="Maintenance entry" onSubmit={e=>{e.preventDefault();void save()}}><div className="editor-fields">
      <label>Work performed<select aria-label="Maintenance category" value={category} onChange={e=>setCategory(e.target.value)}>{Object.entries(categories).map(([key,label])=><option key={key} value={key}>{label}</option>)}</select></label>
      <label>Performed on<input aria-label="Performed on" type="date" required value={performed} onChange={e=>setPerformed(e.target.value)}/></label>
      <label>Next due (optional)<input aria-label="Maintenance next due" type="date" value={due} onChange={e=>setDue(e.target.value)}/></label>
    </div><label className="maintenance-note">Notes<textarea aria-label="Maintenance notes" maxLength={2000} value={note} onChange={e=>setNote(e.target.value)}/></label>
    <button className="button primary" disabled={busy}><Plus size={14}/>Add maintenance record</button></form>
    {entries.length>0&&<div className="table-scroll"><table><thead><tr><th>Performed</th><th>Work</th><th>Notes</th><th>Due</th><th/></tr></thead><tbody>{entries.map(e=><tr key={e.id}><td>{e.performed_on}</td><td>{categories[e.category as keyof typeof categories]??e.category}</td><td className="maintenance-note-cell">{e.note||'—'}</td><td>{e.due_on||'—'}</td><td><button className="icon-button" disabled={busy} aria-label={`Remove ${categories[e.category as keyof typeof categories]??e.category} record from ${e.performed_on}`} onClick={()=>void remove(e)}><Trash2 size={14}/></button></td></tr>)}</tbody></table></div>}
    <p className="small-note">A log entry records what you report. It does not reset the mower’s blade counter or prove physical work. Example and real mower records stay separate.</p>
  </section>
}

export function DataTools({workspace:w}:{workspace:Workspace}) {
  return <section className="panel"><span className="eyebrow">YOUR DATA</span><h3>Backups and complete history</h3>
    <p>Download the selected {w.mode==='demo'?'example workspace':'mower'}’s saved installation map, reported settings, cached details, maintenance and complete recorded observations. The archive includes hashes for verification and excludes saved login credentials and firmware.</p>
    <div className="toolbar-actions local-data-tools"><a className="button primary" href="/api/backups/installation" download><ArrowDownToLine size={15}/>Download reference backup</a><a className="button secondary" href="/api/export/all" download><ArrowDownToLine size={15}/>Export complete history</a></div>
    <p className="small-note">This is a reference export, not an installable mower restore package. It contains precise lawn and location data. The complete-history download uses one JSON object per line; the ordinary history screen still shows the latest 100 observations. Reference archives are bounded to 32 MiB.</p>
  </section>
}

export function HelpPanel() {
  return <section className="panel"><BookOpen size={24}/><h3>Connection and feature help</h3>
    <p>Use your Husqvarna developer application’s key and secret on Connections. They are separate from the mower PIN and are saved with Windows encryption. Disconnect keeps the login; Forget saved login removes it.</p>
    <p>Cloud controls and supported settings use your existing account. “API accepted” is separate from the mower’s reported result. Check status never resends the command. An unknown outcome is retained so you can inspect it before trying again.</p>
    <p>The EPOS base map and nearby position overlays are verified. Ground notes and map comparison are available. Slope, automatic incident and verified cutting layers still need their telemetry. A missed Bluetooth connection does not by itself establish a mower fault.</p>
    <p>The PC must be running. Phone-size layout is supported; authenticated phone network access is still planned. Available features are implemented in this app; each live qualification limit is recorded in the feature plan and project documentation.</p>
  </section>
}
