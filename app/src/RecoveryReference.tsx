import {useEffect,useState} from 'react'
import {api} from './api'
import {useDisplay} from './preferenceContext'

type Capture = {started_utc:string;finished_utc:string;source_sha256:string}
type Row = {id:string;group:string;label:string;before:string|null;after:string|null;comparison:'same'|'changed'|'unknown'}
type Reference = {status:'needs_import';mower_id:string}|{
  status:'ready';mower_id:string;main_version:string;captures:[Capture,Capture];rows:Row[];
}

export default function RecoveryReference({mowerId}:{mowerId:string}) {
  const display=useDisplay()
  const [reference,setReference]=useState<Reference|null>(null),[error,setError]=useState('')
  useEffect(()=>{
    let active=true
    const params=new URLSearchParams({expected_mower_id:mowerId})
    const timer=window.setTimeout(()=>void api<Reference>(`recovery-reference?${params}`).then(result=>{
      if (!active) return
      if (result.mower_id!==mowerId) throw new Error('The selected mower changed. Reload its saved reference.')
      setReference(result)
    }).catch(failure=>{
      if (active) setError(failure instanceof Error?failure.message:'The saved comparison is unavailable.')
    }),0)
    return ()=>{active=false;window.clearTimeout(timer)}
  },[mowerId])
  return <section className="panel" aria-label="Saved STOP and Start comparison">
    <span className="eyebrow">HISTORICAL NATIVE READINGS</span><h3>Saved STOP and Start comparison</h3>
    {error && <p className="notice error" role="alert">{error}</p>}
    {!reference && !error && <p>Loading the saved comparison…</p>}
    {reference?.status==='needs_import' && <p>Import the witnessed capture pair on this PC to view its comparison.</p>}
    {reference?.status==='ready' && <>
      <p>Saved reference for {reference.main_version}. Each column shows readings collected during its capture window.</p>
      <div className="table-scroll"><table aria-label="Archived recovery readings">
        <thead><tr><th scope="col">Reading</th>{reference.captures.map((capture,index)=><th key={capture.source_sha256} scope="col">
          <strong>{index===0?'Stopped capture':'After local Start'}</strong><br/>
          <time dateTime={capture.started_utc} title={capture.started_utc}>{display.date(capture.started_utc)}</time> –{' '}
          <time dateTime={capture.finished_utc} title={capture.finished_utc}>{display.date(capture.finished_utc,true)}</time>
        </th>)}<th scope="col">Comparison</th></tr></thead>
        <tbody>{reference.rows.map(row=><tr key={row.id}>
          <th scope="row"><small>{row.group}</small><br/>{row.label}</th><td>{row.before??'Unknown'}</td><td>{row.after??'Unknown'}</td>
          <td>{row.comparison==='changed'?<strong>Changed</strong>:row.comparison==='same'?'Same':'Unknown'}</td>
        </tr>)}</tbody>
      </table></div>
      <p className="small-note">The second capture was taken during Planning after a working local Start. Current recovery needs its own observation.</p>
    </>}
  </section>
}
