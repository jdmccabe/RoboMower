import {useState} from 'react'
import {RotateCcw} from 'lucide-react'
import {CommandResult} from './CommandPanel'
import type {Action} from './CommandPanel'
import type {Workspace} from './types'

export function BladeCounter({workspace:w,act,busy}:{workspace:Workspace;act:Action;busy:boolean}){
 const [open,setOpen]=useState(false),[confirmed,setConfirmed]=useState(false)
 const raw=w.snapshot.statistics.cuttingBladeUsageTime
 const seconds=typeof raw==='number'&&Number.isFinite(raw)&&raw>=0&&raw<=1e12?raw:null
 const stopped=['PAUSED','STOPPED','RESTRICTED'].includes(w.snapshot.status.state??'')&&['PARKED_IN_CS','CHARGING','STOPPED_IN_GARDEN'].includes(w.snapshot.status.activity??'')
 const allowed=w.mode==='live'&&w.snapshot.connected===true&&stopped&&seconds!==null&&seconds>0
 async function reset(){if(!allowed||!confirmed||busy)return;setOpen(false);setConfirmed(false);await act('commands',{request_id:crypto.randomUUID(),expected_mower_id:w.snapshot.mower.id,kind:'ResetBladeCounter',params:{expected_seconds:seconds,confirm_blades_changed:true}})}
 return <section className="panel blade-counter"><div className="panel-heading"><div><span className="eyebrow">REPORTED BLADE USAGE</span><h3>Blade-use counter</h3></div><RotateCcw size={20}/></div>
  <p>{seconds===null?'This mower does not currently report a usable blade-use counter.':`Usage since last reset: ${(seconds/3600).toLocaleString(undefined,{maximumFractionDigits:1})} h (${seconds.toLocaleString()} seconds).`}</p>
  {!stopped&&seconds!==null&&<p className="small-note">Pause or park the mower, then refresh status to prepare a reset.</p>}
  {seconds===0&&<p className="small-note">The reported counter is already zero.</p>}
  {open?<form className="settings-editor" aria-label="Blade counter reset confirmation" onSubmit={e=>{e.preventDefault();void reset()}}>
   <p>Reset the displayed usage to zero after changing the cutting blades. This changes the mower's counter. Your maintenance log is kept separately.</p>
   <label className="check"><input type="checkbox" checked={confirmed} onChange={e=>setConfirmed(e.target.checked)}/>I changed the cutting blades</label>
   <div className="toolbar-actions"><button className="button primary" disabled={busy||!allowed||!confirmed}>Confirm blade counter reset</button><button type="button" className="button secondary" disabled={busy} onClick={()=>{setOpen(false);setConfirmed(false)}}>Cancel counter reset</button></div>
  </form>:<button className="button secondary" disabled={busy||!allowed} onClick={()=>setOpen(true)}>Prepare counter reset</button>}
  {w.commands?.[0]?.kind==='ResetBladeCounter'&&<CommandResult workspace={w} act={act} busy={busy}/>}
 </section>
}
