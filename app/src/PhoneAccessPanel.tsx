import {useEffect,useRef,useState} from 'react'
import {api} from './api'
import {useDisplay} from './preferenceContext'
import type {PhoneDevice,Workspace} from './types'

type Status={enabled:boolean;url:string|null;devices:PhoneDevice[];certificate_sha256:string|null;certificate_expires_at:string|null}
type Pairing={code:string;expires_at:string}

function PhoneSettings() {
  const display=useDisplay()
  const [status,setStatus]=useState<Status|null>(null)
  const [address,setAddress]=useState(''),[port,setPort]=useState('8443'),[name,setName]=useState('Android phone')
  const [pairing,setPairing]=useState<Pairing|null>(null)
  const [error,setError]=useState(''),[busy,setBusy]=useState(false)
  const writing=useRef(false),generation=useRef(0)

  useEffect(()=>{
    let active=true,reading=false
    async function read() {
      if(writing.current||reading) return
      reading=true
      const sequence=++generation.current
      try {
        const result=await api<Status>('phone')
        if(active&&sequence===generation.current) setStatus(result)
      } catch(cause) {
        if(active&&sequence===generation.current) setError(cause instanceof Error?cause.message:'Could not read phone access.')
      } finally {reading=false}
    }
    void read()
    const timer=window.setInterval(()=>void read(),5000)
    return()=>{active=false;window.clearInterval(timer)}
  },[])

  useEffect(()=>{
    if(!pairing) return
    const delay=Math.max(0,Date.parse(pairing.expires_at)-Date.now())
    const timer=window.setTimeout(()=>setPairing(null),delay)
    return()=>window.clearTimeout(timer)
  },[pairing])

  async function run(work:()=>Promise<void>) {
    if(writing.current) return
    writing.current=true;generation.current++;setBusy(true);setError('')
    try {await work()}
    catch(cause){setError(cause instanceof Error?cause.message:'Could not change phone access.')}
    finally {writing.current=false;setBusy(false)}
  }

  async function change(endpoint:string,values:unknown={}) {
    await run(async()=>{
      const result=await api<Status>(endpoint,values)
      setStatus(result)
      if(!result.enabled) setPairing(null)
    })
  }

  return <div className="phone-settings">
    <p>Use the same app from a phone on your private network while the PC service is running.</p>
    {error&&<div role="alert" className="notice error">{error}</div>}
    {!status&&<p role="status">Reading phone access…</p>}
    {status&&!status.enabled&&<form aria-label="Start phone access" className="command-options" onSubmit={event=>{
      event.preventDefault();void change('phone/start',{address:address.trim(),port:Number(port)})
    }}>
      <div className="editor-fields">
        <label>PC private IPv4 address<input required value={address} onChange={event=>setAddress(event.target.value)} placeholder="192.168.1.50" maxLength={15}/></label>
        <label>HTTPS port<input required type="number" min="1024" max="65535" step="1" value={port} onChange={event=>setPort(event.target.value)}/></label>
      </div>
      <p className="small-note">Run <code>ipconfig</code> on the PC to find the IPv4 address for its current network.</p>
      <button className="button primary" disabled={busy}>Start phone access</button>
    </form>}
    {status?.enabled&&<>
      <div className="command-result">
        <strong>Phone access is running</strong>
        <div className="editor-fields phone-address"><label>Phone address<input readOnly value={status.url??''} onFocus={event=>event.target.select()}/></label></div>
        <p>Copy the certificate to your phone and install it as a CA certificate. Then open the address above in your phone’s browser.</p>
        <a className="button secondary" href="/api/phone/trust-certificate" download>Download trust certificate</a>
        <p className="small-note">Certificate expires {display.date(status.certificate_expires_at)}. SHA-256 <code>{status.certificate_sha256}</code></p>
      </div>
      <form className="command-options" aria-label="Create pairing code" onSubmit={event=>{
        event.preventDefault();void run(async()=>setPairing(await api<Pairing>('phone/pairing',{name:name.trim()})))
      }}>
        <label>Device name<input required value={name} maxLength={60} onChange={event=>setName(event.target.value)}/></label>
        <button className="button primary" disabled={busy||!name.trim()}>Create pairing code</button>
      </form>
      {pairing&&<div className="command-result" role="status" aria-label="Pairing code">
        <strong>Enter this code on your phone</strong><p className="phone-pairing-code"><code>{pairing.code}</code></p>
        <p>Use it once before {display.date(pairing.expires_at,true)}.</p>
      </div>}
      <button className="button secondary" type="button" disabled={busy} onClick={()=>void change('phone/stop')}>Stop phone access</button>
    </>}
    {status&&<div className="phone-devices">
      <h3>Paired devices</h3>
      {status.devices.length===0?<p>No phones are paired.</p>:<ul className="condition-list">
        {status.devices.map(device=><li key={device.id}><strong>{device.name}</strong><p>Expires {display.date(device.expires_at)}.</p>
          <button className="button secondary" type="button" disabled={busy} aria-label={`Revoke ${device.name}`}
            onClick={()=>void change(`phone/devices/${device.id}/revoke`)}>Revoke access</button></li>)}
      </ul>}
    </div>}
  </div>
}

function PhoneSession({device}:{device:PhoneDevice|null|undefined}) {
  const display=useDisplay()
  const [busy,setBusy]=useState(false),[error,setError]=useState('')
  async function signOut() {
    setBusy(true);setError('')
    try {await api('phone/sign-out',{});window.location.replace('/pair')}
    catch(cause){setError(cause instanceof Error?cause.message:'Could not sign out.');setBusy(false)}
  }
  return <section className="panel" aria-label="Phone session">
    <h3>Phone session</h3>
    {device&&<p>{device.name} · expires {display.date(device.expires_at)}.</p>}
    <p>Manage paired devices in RoboMower settings on the PC.</p>
    {error&&<p role="alert">{error}</p>}
    <button className="button secondary" type="button" disabled={busy} onClick={()=>void signOut()}>Sign out of this phone</button>
  </section>
}

export default function PhoneAccessPanel({workspace}:{workspace:Workspace}) {
  const [open,setOpen]=useState(false)
  if(workspace.access_role==='phone') return <PhoneSession device={workspace.phone_device}/>
  return <section className="panel" aria-label="Phone access"><details onToggle={event=>setOpen(event.currentTarget.open)}>
    <summary>Phone access</summary>
    {open&&<PhoneSettings/>}
  </details></section>
}
