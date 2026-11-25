import {useState} from 'react'
import type {FormEvent} from 'react'
import {Check, CheckCircle2, KeyRound, LoaderCircle, Plug, Radio, ShieldCheck, Trash2, TriangleAlert, Wifi} from 'lucide-react'
import {NavLink} from 'react-router-dom'
import EposStatusPanel from './EposStatusPanel'
import ConnectivityPanel from './ConnectivityPanel'
import type {Workspace} from './types'
import {useDisplay} from './preferenceContext'

type Action = (endpoint: string, body?: unknown) => Promise<boolean>
export function ConnectionsView({workspace: w, act, busy}: {workspace: Workspace; act: Action; busy: boolean}) {
  const display=useDisplay()
  const [key, setKey] = useState(''), [secret, setSecret] = useState('')
  const [phase, setPhase] = useState<'idle'|'connecting'|'connected'|'failed'>('idle')
  const connection = w.connection
  const phone=w.access_role==='phone'
  const active = w.mode === 'live'
  const saved = connection?.saved_credentials ?? false
  const connecting = phase === 'connecting' || connection?.state === 'connecting'
  const failed = phase === 'failed' || connection?.state === 'failed'
  const canSubmit = (key && secret) || (!key && !secret && (saved || w.env_credentials_available))

  async function connect(event: FormEvent) {
    event.preventDefault(); setPhase('connecting')
    const success = await act('connect', {key: key || null, secret: secret || null})
    setPhase(success ? 'connected' : 'failed')
    if (success) {setKey(''); setSecret('')}
  }
  return <><div className={phone?undefined:'two-column'}>
    {!phone&&<section className="panel connection-form">
      <span className="section-icon"><Wifi size={24}/></span><h2>Connect through Husqvarna</h2>
      <p>Your application key and secret are encrypted for your Windows account on this PC. The app reconnects automatically after restart.</p>
      {saved && <div className="notice saved-login"><ShieldCheck size={18}/><span>Login saved on this PC. Leave the fields empty to use it.</span></div>}
      {!saved && w.env_credentials_available && <div className="notice"><Check size={17}/>Server credentials are available. Leave both fields empty to use them.</div>}
      <form onSubmit={event => void connect(event)}>
        <label>Application key<input value={key} onChange={event => {setKey(event.target.value); setPhase('idle')}} autoComplete="off" spellCheck={false} maxLength={512} placeholder={saved ? 'Saved — leave empty to reuse' : ''}/></label>
        <label>Application secret<input type="password" value={secret} onChange={event => {setSecret(event.target.value); setPhase('idle')}} autoComplete="new-password" maxLength={2048} placeholder={saved ? 'Saved securely on this PC' : ''}/></label>
        <button className={`button primary ${phase === 'connected' ? 'connection-success' : ''}`} disabled={busy || connecting || !canSubmit}>
          {connecting ? <LoaderCircle className="map-loading-icon" size={17}/> : phase === 'connected' ? <CheckCircle2 size={17}/> : <Plug size={17}/>}
          {connecting ? 'Connecting…' : phase === 'connected' ? 'Connected' : saved ? 'Connect saved account' : 'Connect account'}
        </button>
      </form>
      {phase === 'connected' && <div className="connection-result success" role="status"><CheckCircle2 size={18}/>Connection established.{saved && ' Your login is saved.'}</div>}
      {failed && <div className="connection-result failure" role="alert"><TriangleAlert size={18}/><span>{connection?.state === 'failed' ? connection.message : 'Connection failed. Check the credentials, connected APIs and network.'}</span></div>}
      <p className="small-note">No password or secret is sent back to the browser. Credentials are saved only after a successful account connection.</p>
    </section>}
    <div>
      <section className={`panel current-connection ${active ? 'connected' : failed ? 'failed' : ''}`} aria-label="Current connection">
        <div className="panel-heading"><div><span className="eyebrow">CURRENT CONNECTION</span><h3>{active ? 'Husqvarna cloud' : 'No cloud connection'}</h3></div>
          <span className={`badge ${active ? 'ready' : failed ? 'research' : ''}`}>
            {connecting ? 'Connecting…' : active ? 'Connected' : failed ? 'Connection failed' : 'Disconnected'}
          </span>
        </div>
        {active && <div className="connected-summary"><CheckCircle2 size={25}/><div><strong>Account connection established</strong><small>{w.snapshot.mower.name} · {w.snapshot.mower.model}</small></div></div>}
        <dl className="definition-list">
          {!phone&&<><dt>Login storage</dt><dd>{saved ? 'Saved with Windows encryption' : 'Not saved'}</dd></>}
          <dt>Last connected</dt><dd>{connection?.connected_at ? display.date(connection.connected_at) : 'Not connected yet'}</dd>
          <dt>Mower connection</dt><dd>{active ? w.snapshot.connected === true ? 'Reported online' : w.snapshot.connected === false ? 'Reported offline' : 'Not reported' : 'Not connected'}</dd>
          <dt>Access</dt><dd>{w.read_only ? 'Read only' : 'Cloud status, controls and settings'}</dd><dt>Nearby Bluetooth</dt><dd>{w.nearby_locations?.busy?'Reading positions…':w.nearby_locations?.configured?'Location reader configured':'Not configured'}</dd><dt>Phone access</dt><dd><NavLink to="/settings">{phone?'Paired device session':'Phone access settings'}</NavLink></dd>
        </dl>
        {!phone&&connection?.storage_error && <div className="notice error">{connection.storage_error}</div>}
        {active && <><label>Mower<select value={w.snapshot.mower.id} disabled={busy} onChange={event => void act('refresh',{mower_id:event.target.value})}>{w.mowers.map(m => <option key={m.id} value={m.id}>{m.name}</option>)}</select></label>
          {!phone&&<button className="button secondary" disabled={busy} onClick={() => {setPhase('idle'); void act('demo',{})}}>Disconnect cloud</button>}</>}
        {!phone&&saved && <button className="button forget-login" disabled={busy} onClick={async () => {setPhase('idle'); await act('credentials/forget',{}); setKey(''); setSecret('')}}><Trash2 size={14}/>Forget saved login</button>}
        {phone&&<p>Manage the Husqvarna login on the PC.</p>}
      </section>
      {!phone&&<section className="panel subtle-panel"><KeyRound size={23}/><h3>Remembered by this PC</h3><p>Disconnecting ends this session and keeps your login. Forget saved login removes it. Paired phones use the account connection on this PC.</p><Radio size={19}/></section>}
    </div>
  </div>
    {active&&<EposStatusPanel key={w.snapshot.mower.id} workspace={w}/>}
    {active&&<ConnectivityPanel key={`connectivity-${w.snapshot.mower.id}`} workspace={w}/>}
  </>
}
