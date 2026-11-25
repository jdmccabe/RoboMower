import {useEffect, useState} from 'react'
import {Download, RefreshCw, Search} from 'lucide-react'
import {api} from './api'
import {useDisplay} from './preferenceContext'
import {useDetail} from './useDetail'
import {mowerClock} from './time'
import type {Workspace} from './types'

export function DetailHeading({title,stamp,busy,download}:{title:string;stamp?:string;busy:boolean;download:()=>Promise<void>}) {
  const display=useDisplay()
  return <div className="panel-heading"><div><span className="eyebrow">REPORTED BY YOUR MOWER</span><h3>{title}</h3>
    {stamp&&<p>Read {display.date(stamp)}</p>}</div><button className="button secondary" disabled={busy} onClick={()=>void download()}>
      {busy?<RefreshCw size={15} className="map-loading-icon"/>:<Download size={15}/>}Refresh</button></div>
}

type Fault={code:number;label:string;symbol:string;explicit_native_policy:boolean;fatal_with_override_off:boolean;confirmable_with_override_off:boolean}
type Catalogue={scope:string;counts:Record<string,number>;messages:Fault[];dashboard_manual_states:string[];dashboard_manual_activity:{states:string[];activity:string;mode_exclusion:string;inactive_reason_exclusions:string[]}}
function useFaults() {
  const [catalogue,setCatalogue]=useState<Catalogue|null>(null),[error,setError]=useState('')
  useEffect(()=>{let active=true;void api<Catalogue>('fault-catalogue').then(r=>{if(active)setCatalogue(r)}).catch(()=>{if(active)setError('The local fault reference could not be loaded.')});return()=>{active=false}},[])
  return {catalogue,error}
}

export function MessageHistory({workspace:w}:{workspace:Workspace}) {
  const {result,busy,error,download}=useDetail<{messages:{time:number;code:number;severity:string;latitude?:number;longitude?:number}[]}>('messages',w.snapshot.mower.id,w.mode==='live')
  const {catalogue}=useFaults()
  if(w.mode!=='live')return <section className="panel"><h3>Mower messages</h3><p>Connect the mower account to read its message history.</p></section>
  return <section className="panel"><DetailHeading title="Mower messages" stamp={result?.observed_at} busy={busy} download={download}/>
    {error&&<div className="notice error" role="alert">{error}{result&&' The previous messages are retained.'}</div>}
    {result ? result.data.messages.length ? <div className="table-scroll"><table><thead><tr><th>Mower clock</th><th>Severity</th><th>Code</th><th>Message reference</th><th>Location</th></tr></thead>
      <tbody>{result.data.messages.map((m,i)=><tr key={`${m.time}-${m.code}-${i}`}><td>{mowerClock(m.time,'message')}</td><td>{m.severity}</td><td>{m.code}</td><td>{catalogue?.messages.find(f=>f.code===m.code)?.label??'No description in the inspected firmware reference'}</td>
        <td>{typeof m.latitude==='number'&&typeof m.longitude==='number'?<details><summary>Reported coordinates</summary>{m.latitude.toFixed(7)}, {m.longitude.toFixed(7)}</details>:'Not reported'}</td></tr>)}</tbody></table></div> : <p>The mower returned an empty message history.</p> : <p>{busy?'Reading cloud message history…':'No messages downloaded yet.'}</p>}
    <p className="small-note">Message timestamps are the mower’s local clock, without a browser timezone conversion. Labels use the inspected Main 112.3 reference; they do not establish that a fault has cleared.</p>
  </section>
}

export function FaultCatalogue() {
  const {catalogue,error}=useFaults(),[query,setQuery]=useState(''),[filter,setFilter]=useState('all')
  const rows=catalogue?.messages.filter(f=>`${f.code} ${f.label} ${f.symbol}`.toLowerCase().includes(query.toLowerCase()) &&
    (filter==='all'||filter==='fatal'&&f.fatal_with_override_off||filter==='confirmable'&&f.confirmable_with_override_off||filter==='default'&&!f.explicit_native_policy))??[]
  return <section className="panel"><div className="panel-heading"><div><span className="eyebrow">INSPECTED MAIN 112.3</span><h3>Stop conditions and fault reference</h3></div><span className="badge">Read only</span></div>
    {error&&<div className="notice error">{error}</div>}
    <p>“Manual action required” describes several app states. It does not identify a single fault or prove the intermittent lockup.</p>
    {catalogue&&<><ul className="condition-list"><li>Off, waiting for safety PIN, pending start, stopped, or unknown state.</li><li>In operation or restricted, with stopped-in-garden activity, except point-of-interest mode or planning/searching-for-satellites inactivity.</li></ul>
      <p className="small-note">Reference policy only: {catalogue.counts.explicit_policy_rows} explicit rows, plus enum values that use default policy. This does not define physical fault-clear conditions or grant permission to resume.</p>
      <div className="fault-filters"><label><Search size={15}/><input aria-label="Search fault reference" placeholder="Code or description" value={query} onChange={event=>setQuery(event.target.value)}/></label>
        <select aria-label="Fault policy filter" value={filter} onChange={event=>setFilter(event.target.value)}><option value="all">All messages</option><option value="fatal">Fatal policy</option><option value="confirmable">Confirmable policy</option><option value="default">Default policy</option></select></div>
      <details><summary>{rows.length} matching message codes</summary><div className="table-scroll"><table><thead><tr><th>Code</th><th>Description</th><th>Fatal</th><th>Confirmable</th><th>Policy</th></tr></thead><tbody>{rows.map(f=><tr key={f.code}><td>{f.code}</td><td>{f.label}</td><td>{f.fatal_with_override_off?'Yes':'No'}</td><td>{f.confirmable_with_override_off?'Yes':'No'}</td><td>{f.explicit_native_policy?'Explicit':'Default'}</td></tr>)}</tbody></table></div></details></>}
  </section>
}
