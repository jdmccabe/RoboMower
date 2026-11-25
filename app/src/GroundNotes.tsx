import {useState} from 'react'
import {NavLink} from 'react-router-dom'
import {MapPin,Plus,Save,Trash2,X} from 'lucide-react'
import {useDisplay} from './preferenceContext'
import type {useGroundNotes} from './useGroundNotes'
import './ground-notes.css'
type Controller=ReturnType<typeof useGroundNotes>
const kinds={wet:'Wet ground',root:'Root / uneven ground',obstruction:'Temporary obstruction',note:'Ground note'}
export function GroundNotesPanel({notes:n,compact=false,focusMap}:{notes:Controller;compact?:boolean;focusMap:()=>void}){
 const display=useDisplay(),[removing,setRemoving]=useState<string|null>(null)
 if(compact)return n.visible.length?<div className="ground-notes-compact">{n.visible.length} saved ground note{n.visible.length===1?'':'s'} · <NavLink to="/lawn">View lawn notes</NavLink></div>:null
 const editing=n.draft.point!==null||n.placing||n.draft.revision!==null
 const feet=display.values.units==='imperial',factor=feet?304.8:1000
 return <section className="ground-notes-panel" aria-label="Lawn ground notes"><div className="panel-heading"><div><span className="eyebrow">YOUR SAVED LAWN NOTES</span><h3>Ground notes & temporary hazards</h3><p>{n.visible.length} visible · {n.entries.length} saved</p></div><button className="button secondary" disabled={n.busy} onClick={()=>{n.start();focusMap()}}><Plus size={14}/>Add ground note</button></div>
  {n.error&&<div className="notice error" role="alert">{n.error}</div>}{n.message&&<p role="status" className="saved-message">{n.message}</p>}
  {n.placing&&<div className="notice" role="status">Tap or click a location on the map above. Dragging still pans the map.</div>}
  {editing&&<form className="ground-note-form" onSubmit={e=>{e.preventDefault();void n.save()}}><div className="ground-note-fields"><label>Type<select aria-label="Ground note type" value={n.draft.kind} onChange={e=>n.setDraft(d=>({...d,kind:e.target.value as typeof d.kind}))}>{Object.entries(kinds).map(([key,label])=><option key={key} value={key}>{label}</option>)}</select></label>
   <label>Radius ({feet?'ft':'m'})<input aria-label="Ground note radius" type="number" min={feet?0.4:0.1} max={feet?164:50} step="0.1" required value={Number((n.draft.radius_mm/factor).toFixed(1))} onChange={e=>n.setDraft(d=>({...d,radius_mm:Math.round(Number(e.target.value)*factor)}))}/></label>
   <label>Expires (browser local time)<input aria-label="Ground note expiry" type="datetime-local" value={n.draft.expires_local} onChange={e=>n.setDraft(d=>({...d,expires_local:e.target.value}))}/></label>
   <label className="ground-note-text">Note<textarea aria-label="Ground note text" required maxLength={1000} value={n.draft.text} onChange={e=>n.setDraft(d=>({...d,text:e.target.value}))} placeholder="What should you remember about this spot?"/></label></div>
   <div className="toolbar-actions"><span className="small-note">{n.draft.point?'Location chosen.':'Location still needed.'}</span><button type="button" className="button secondary" disabled={n.busy} onClick={()=>{n.setPlacing(true);focusMap()}}><MapPin size={14}/>Choose location on map</button><button className="button primary" disabled={n.busy||!n.draft.point}><Save size={14}/>Save ground note</button><button type="button" className="button secondary" disabled={n.busy} onClick={n.reset}><X size={14}/>Cancel note</button></div>
  </form>}
  {n.entries.length>0&&<><label className="preference-switch"><input type="checkbox" checked={n.showExpired} onChange={e=>n.setShowExpired(e.target.checked)}/>Show expired notes on this map</label><ul className="ground-note-list">{n.entries.map(note=><li key={note.id} data-ground-note={note.id}><div><strong>{kinds[note.kind]}{note.expired?' · expired':''}{!note.current_map?' · previous map export':''}</strong><p>{note.text}</p><small>{display.distance(note.radius_mm/1000)} radius{note.expires_at?` · expires ${display.date(note.expires_at)}`:' · no expiry'}</small>{!note.current_map&&<small>Hidden from the current map. Choose a new location to use it here.</small>}</div>
   <div className="toolbar-actions"><button className="button secondary" disabled={n.busy} onClick={()=>{n.edit(note,!note.current_map);if(!note.current_map)focusMap()}}>{note.current_map?'Edit note':'Place on current map'}</button>{removing===note.id?<><button className="button secondary" disabled={n.busy} onClick={()=>void n.remove(note).then(()=>setRemoving(null))}>Confirm remove note</button><button className="button secondary" onClick={()=>setRemoving(null)}>Keep note</button></>:<button className="icon-button" disabled={n.busy} aria-label={`Remove note: ${note.text}`} onClick={()=>setRemoving(note.id)}><Trash2 size={16}/></button>}</div></li>)}</ul></>}
  <p className="small-note">Notes and radius areas are saved on this PC. They do not change the mower's allowed areas or route planning. Expired notes stay in the list; notes from a different map export need explicit repositioning.</p>
 </section>
}
