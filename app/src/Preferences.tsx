import {useCallback,useEffect,useState} from 'react'
import type {ReactNode} from 'react'
import {RefreshCw,Save,Settings2} from 'lucide-react'
import {api} from './api'
import {defaultPreferences} from './display'
import type {DisplayPreferences} from './display'
import {PreferencesContext,usePreferences} from './preferenceContext'
import type {PreferenceDocument as Document,PreferenceContextValue as Context} from './preferenceContext'
import './activity.css'

export function PreferencesProvider({children}:{children:ReactNode}){
 const [doc,setDoc]=useState<Document>({values:defaultPreferences,revision:'',timezones:['system','UTC']}),[ready,setReady]=useState(false),[error,setError]=useState(''),[busy,setBusy]=useState(false)
 const [message,setMessage]=useState('')
 const [generation,setGeneration]=useState(0)
 const load=useCallback(async()=>{try{setDoc(await api<Document>('preferences'));setGeneration(g=>g+1);setReady(true);setError('');setMessage('')}catch{setError('Could not load saved preferences. Display defaults are in use.')}},[])
 useEffect(()=>{const timer=setTimeout(()=>void load(),0);return()=>clearTimeout(timer)},[load])
 useEffect(()=>{document.body.style.zoom=String(doc.values.text_scale);document.documentElement.dataset.reducedMotion=String(doc.values.reduced_motion)},[doc.values])
 async function save(values:DisplayPreferences,revision:string){setBusy(true);setError('');setMessage('');try{setDoc(await api<Document>('preferences',{values,revision}));setMessage('Preferences saved on this PC.');return true}catch(e){setError(e instanceof Error?e.message:'Preferences were not saved.');return false}finally{setBusy(false)}}
 return <PreferencesContext.Provider value={{...doc,ready,error,message,generation,busy,load,save}}>{children}</PreferencesContext.Provider>
}

const categories=[['fault_alerts','Faults'],['completion_alerts','Reported area completion'],['charging_alerts','Charging'],['connection_alerts','Cloud online/offline'],['satellite_alerts','Satellite search over ten minutes'],['firmware_alerts','Reported update state']] as const
function PreferenceForm({saved}:{saved:Context}){
 const [draft,setDraft]=useState(saved.values),[message,setMessage]=useState(''),[permission,setPermission]=useState(typeof Notification==='undefined'?'unavailable':Notification.permission)
 const set=<K extends keyof DisplayPreferences>(key:K,value:DisplayPreferences[K])=>{setDraft(d=>({...d,[key]:value}));setMessage('')}
 async function permissionRequest(){try{setPermission(await Notification.requestPermission())}catch{setMessage('This browser cannot request desktop notifications. The in-app inbox remains available.')}}
 return <form onSubmit={e=>{e.preventDefault();void saved.save(draft,saved.revision).then(ok=>{if(ok)setMessage('Preferences saved on this PC.')})}}>
  <div className="preference-grid"><label>Distance units<select aria-label="Distance units" value={draft.units} onChange={e=>set('units',e.target.value as DisplayPreferences['units'])}><option value="metric">Metric</option><option value="imperial">Imperial</option></select></label>
  <label>Time format<select aria-label="Time format" value={draft.time_format} onChange={e=>set('time_format',e.target.value as DisplayPreferences['time_format'])}><option value="system">Browser default</option><option value="12">12 hour</option><option value="24">24 hour</option></select></label>
  <label>Display timezone<select aria-label="Display timezone" value={draft.timezone} onChange={e=>set('timezone',e.target.value)}>{saved.timezones.map(z=><option key={z} value={z}>{z==='system'?'Browser timezone':z.replaceAll('_',' ')}</option>)}</select></label>
  <label>Interface size<select aria-label="Interface size" value={draft.text_scale} onChange={e=>set('text_scale',Number(e.target.value) as DisplayPreferences['text_scale'])}><option value={1}>Normal</option><option value={1.15}>Larger (115%)</option><option value={1.3}>Largest (130%)</option></select></label></div>
  <label className="preference-switch"><input type="checkbox" checked={draft.reduced_motion} onChange={e=>set('reduced_motion',e.target.checked)}/>Reduce motion</label>
  <p className="small-note">PC observation timestamps use these display settings. Mower-local schedules and message clocks retain their original clock meaning. Interface language: English.</p>
  <h3 className="spaced">Desktop notifications</h3><p className="small-note">Permission: {permission}. Notifications need this app open, and new observations need explicit refresh or the recorder. The inbox keeps events during quiet hours. Browser/OS delivery is best effort.</p>
  <div className="toolbar-actions"><label className="preference-switch"><input type="checkbox" checked={draft.desktop_notifications} onChange={e=>set('desktop_notifications',e.target.checked)}/>Enable desktop notifications</label>{permission!=='granted'&&permission!=='unavailable'&&<button type="button" className="button secondary" onClick={()=>void permissionRequest()}>Request browser permission</button>}</div>
  <div className="preference-options">{categories.map(([key,label])=><label className="preference-switch" key={key}><input type="checkbox" checked={draft[key]} onChange={e=>set(key,e.target.checked)}/>{label}</label>)}</div>
  <label className="preference-switch"><input type="checkbox" checked={draft.quiet_hours} onChange={e=>set('quiet_hours',e.target.checked)}/>Quiet hours in the selected display timezone</label>
  <div className="preference-grid quiet-times"><label>Quiet hours start<input aria-label="Quiet hours start" type="time" required value={draft.quiet_start} onChange={e=>set('quiet_start',e.target.value)}/></label><label>Quiet hours end<input aria-label="Quiet hours end" type="time" required value={draft.quiet_end} onChange={e=>set('quiet_end',e.target.value)}/></label></div>
  <p className="small-note">Equal start and end means quiet all day. Disabling desktop notifications leaves the in-app alert inbox available.</p>
  <div className="toolbar-actions"><button className="button primary" disabled={saved.busy}><Save size={15}/>{saved.busy?'Saving…':'Save preferences'}</button><button type="button" className="button secondary" disabled={saved.busy} onClick={()=>void saved.load()}><RefreshCw size={15}/>Reload saved preferences</button></div>
  {message&&<p role="status" className="saved-message">{message}</p>}
 </form>
}
export function PreferencesPanel(){const prefs=usePreferences();return <section className="panel"><div className="panel-heading"><div><span className="eyebrow">SAVED ON THIS PC</span><h3>Display & notifications</h3></div><Settings2 size={20}/></div>{prefs.error&&<div className="notice error" role="alert">{prefs.error}</div>}{prefs.message&&<p role="status" className="saved-message">{prefs.message}</p>}{prefs.ready?<PreferenceForm key={`${prefs.revision}-${prefs.generation}`} saved={prefs}/>:<button className="button secondary" onClick={()=>void prefs.load()}>Load preferences</button>}</section>}
